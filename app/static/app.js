"use strict";
const $ = (s, w = document) => w.querySelector(s);
const NAMEN = {wetter: "Wetter", kalender: "Kalender", erinnerungen: "Erinnerungen", uhr: "Uhr", warnung: "Unwetterwarnung", pegel: "Weser", bild: "Bild", divoom: "Divoom"};
const GALERIE = {empfohlen: "Empfohlene Bilder", favoriten: "Meine Favoriten", abos: "Meine Abos", album: "Mein Album"};
const TAGE = {heute: "Nur heute", morgen: "Nur morgen", zwei: "Heute und morgen", woche: "Ganze Woche"};
const ANSICHT = {wetter: {jetzt: "Aktuell", tage: "3 Tage"}, kalender: TAGE, erinnerungen: TAGE, uhr: {}, warnung: {}, pegel: {brake: "Pegel Brake"}};
const REGEL = {taeglich: "täglich", woechentlich: "wöchentlich", monatlich: "monatlich"};
let schirm = 1, Z = null, S = null, version = -1, bearbeite = null, tick = 0;

// Element bauen; Texte immer als Text, nie als HTML
function el(name, attr = {}, ...kinder) {
  const e = document.createElement(name);
  for (const [k, v] of Object.entries(attr)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== "list") e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...kinder.filter(k => k != null));
  return e;
}
let uhrM;
function melde(t) {
  const m = $("#meldung"); m.textContent = t; m.classList.add("da");
  clearTimeout(uhrM); uhrM = setTimeout(() => m.classList.remove("da"), 5000);
}
// Alles bezieht sich auf den Bildschirm, der oben ausgewaehlt ist
const mitSchirm = p => schirm === 1 ? p : p + (p.includes("?") ? "&" : "?") + "schirm=" + schirm;
const schirmName = n => Z.schirme[n - 1] || (n === 1 ? "Pixoo" : "iDotMatrix");
async function api(methode, pfad, daten) {
  let r;
  try {
    r = await fetch(mitSchirm("/api/" + pfad), {method: methode, headers: daten ? {"Content-Type": "application/json"} : {}, body: daten ? JSON.stringify(daten) : undefined});
  } catch { throw new Error("LED Control antwortet nicht. Läuft der Container?"); }
  if (r.status === 204) return null;
  const j = await r.json().catch(() => null);
  if (!r.ok) throw new Error(typeof j?.detail === "string" ? j.detail : "Eine Eingabe passt nicht. Prüfe die Werte.");
  return j;
}
const versuche = f => async (...a) => { try { return await f(...a); } catch (e) { melde(e.message); } };
async function mitKnopf(knopf, text, f) {
  const alt = knopf.textContent; knopf.disabled = true; knopf.textContent = text;
  try { await f(); } catch (e) { melde(e.message); } finally { knopf.disabled = false; knopf.textContent = alt; }
}

// ---------- LED-Vorschau ----------
const led = $("#led").getContext("2d");
const klein = el("canvas", {width: 64, height: 64}).getContext("2d", {willReadFrequently: true});
// Lichtsaum um den Pixoo: 64 Lichtpunkte am Rahmen, jeder nimmt die Farben in seiner Naehe auf.
const schein = $("#schein").getContext("2d"), PUNKTE = 64;
const licht = new Float32Array(PUNKTE * 4), ziel = new Float32Array(PUNKTE * 4);
const punktXY = i => { const s = i >> 4, t = (i % 16 + .5) / 16; return [[t, 0], [1, t], [1 - t, 1], [0, 1 - t]][s]; };
const ruhig = matchMedia("(prefers-reduced-motion: reduce)");
let blende = 0, saumBild, saumBreite = -1;
function leuchte(p) {
  // Bild auf 8 x 8 Felder zusammenfassen
  const feld = new Float32Array(192), ges = [0, 0, 0];
  for (let i = 0; i < 4096; i++) {
    const f = ((i >> 9) * 8 + ((i & 63) >> 3)) * 3;
    for (let c = 0; c < 3; c++) { feld[f + c] += p[i * 4 + c] / 64; ges[c] += p[i * 4 + c] / 4096; }
  }
  for (let i = 0; i < PUNKTE; i++) {
    const [x, y] = punktXY(i), farbe = [0, 0, 0]; let summe = 0;
    for (let f = 0; f < 64; f++) {
      const g = Math.exp(-(((f % 8 + .5) / 8 - x) ** 2 + (((f >> 3) + .5) / 8 - y) ** 2) * 9);
      summe += g; for (let c = 0; c < 3; c++) farbe[c] += feld[f * 3 + c] * g;
    }
    for (let c = 0; c < 3; c++) farbe[c] = farbe[c] / summe * .6 + ges[c] * .4;   // etwas Gesamtfarbe, sonst wird es fleckig
    const hell = Math.max(...farbe), grau = Math.min(...farbe) * .35, voll = 255 / Math.max(1, hell - grau);
    for (let c = 0; c < 3; c++) ziel[i * 4 + c] = (farbe[c] - grau) * voll;
    ziel[i * 4 + 3] = 235 * (1 - Math.exp(-hell / 45));
  }
  if (!blende) blende = requestAnimationFrame(blenden);
}
function blenden() {
  let rest = 0;
  for (let i = 0; i < licht.length; i++) {
    const d = ziel[i] - licht[i]; rest = Math.max(rest, Math.abs(d));
    licht[i] += ruhig.matches ? d : d * .1;
  }
  maleSaum();
  blende = rest > 1 && !ruhig.matches ? requestAnimationFrame(blenden) : 0;
}
function maleSaum() {
  const n = 128, c = $("#schein"), rand = c.offsetWidth ? (c.offsetWidth - led.canvas.offsetWidth) / 2 / c.offsetWidth * n : 12;
  if (rand !== saumBreite) {   // einmal je Groesse: Abstand und naechste Lichtpunkte je Bildpunkt
    saumBreite = rand; saumBild = [];
    const innen = n - 2 * rand, klemm = v => Math.min(1, Math.max(0, v));
    for (let i = 0; i < n * n; i++) {
      const x = (i % n + .5 - rand) / innen, y = ((i / n | 0) + .5 - rand) / innen, kx = klemm(x), ky = klemm(y);
      const weit = Math.hypot(x - kx, y - ky) * innen / rand;
      if (weit >= 1) continue;
      const seite = [ky, 1 - kx, 1 - ky, kx], s = seite.indexOf(Math.min(...seite));
      const pos = (s * 16 + [kx, ky, 1 - kx, 1 - ky][s] * 16 - .5 + PUNKTE) % PUNKTE, a = pos | 0;
      saumBild.push([i * 4, a * 4, (a + 1) % PUNKTE * 4, pos - a, (1 - weit) ** 2 * (1 + weit) * .85]);
    }
  }
  const bild = schein.createImageData(n, n), d = bild.data;
  for (const [i, a, b, t, staerke] of saumBild) {
    for (let k = 0; k < 3; k++) d[i + k] = licht[a + k] * (1 - t) + licht[b + k] * t;
    d[i + 3] = (licht[a + 3] * (1 - t) + licht[b + 3] * t) * staerke;
  }
  schein.putImageData(bild, 0, 0);
}
addEventListener("resize", maleSaum);
let streifen, nr = 0, lauf;
async function zeichne() {
  const wer = schirm, bild = new Image(); bild.src = mitSchirm("/api/bild.png?" + version); await bild.decode();
  if (wer !== schirm) return;
  clearInterval(lauf); streifen = bild; nr = 0; malen();
  if (S.bilder > 1) lauf = setInterval(() => { nr = (nr + 1) % (streifen.height / 64); malen(); }, Math.max(40, S.tempo));
}
function malen() {
  klein.drawImage(streifen, 0, -64 * nr);
  const p = klein.getImageData(0, 0, 64, 64).data;
  leuchte(p);
  led.fillStyle = "#000"; led.fillRect(0, 0, 640, 640);
  for (let i = 0; i < 4096; i++) {
    const [r, g, b] = [p[i * 4], p[i * 4 + 1], p[i * 4 + 2]];
    led.fillStyle = r + g + b ? `rgb(${r},${g},${b})` : "#0d0f16";
    led.fillRect(i % 64 * 10 + 1, (i >> 6) * 10 + 1, 8, 8);
  }
}
function titel(f) {
  if (f.typ === "bild") return f.ansicht === "alle" ? "Eigene Bilder" : "Bild: " + (Z.medien.find(m => m.id === f.ansicht)?.name ?? "gelöscht");
  if (f.typ === "divoom") return "Divoom: " + (GALERIE[f.ansicht] ?? f.name);
  return NAMEN[f.typ];
}
function standText() {
  if (schirm === 1 && !S.ip) return ["Noch kein Pixoo eingetragen. Trag unter „Gerät“ die IP-Adresse ein.", true];
  if (S.fehler) return [S.fehler, true];
  if (!S.verbunden) return ["Verbinde", false];
  if (S.pause) return [schirm === 1 ? "Angehalten. Der Pixoo zeigt sein normales Zifferblatt." : "Angehalten. Der Bildschirm zeigt seine eigene Uhr.", false];
  if (S.popup) return ["Zeigt gerade eine Erinnerung", false];
  if (S.nacht === "aus") return ["Nachts ausgeschaltet", false];
  const f = Z.folien.find(f => f.id === S.folie);
  return [(S.nacht ? "Nachts abgedunkelt, zeigt " : "Verbunden, zeigt ") + (f ? titel(f) : "Uhr") + (S.seiten > 1 ? `, Seite ${S.seite + 1} von ${S.seiten}` : ""), false];
}
async function status() {
  try {
    const wer = schirm, s = await api("GET", "status").catch(e => { if (wer === 1) throw e; });
    if (wer !== schirm) return;
    if (!s) return await wechsle(1);     // der zweite Bildschirm wurde entfernt
    S = s;
    if (S.version !== version) { version = S.version; await zeichne(); }
    // Wurde auf einem anderen Geraet etwas geaendert? Nicht mitten in eine Eingabe hinein neu laden.
    if (S.stand > Z.stand && !zieht && !document.activeElement?.matches("input,select")) {
      Z = await api("GET", "zustand"); if (wer === schirm) zeigeAlles();
    }
    const [t, schlecht] = standText(), st = $("#stand");
    if (st.textContent !== t) st.textContent = t;
    st.classList.toggle("schlecht", schlecht);
    $("#b-pause").textContent = S.pause ? "Diashow starten" : "Diashow anhalten";
    $("#b-weiter").disabled = S.pause;
    document.querySelectorAll("#folien li").forEach(li => li.classList.toggle("laeuft", li.dataset.id === S.folie && !S.pause && !S.popup));
    if (tick++ % 8 === 0) minis();
    fehlerZeigen(); zweiZeigen();
  } catch (e) { $("#stand").textContent = e.message; $("#stand").classList.add("schlecht"); }
  finally { setTimeout(status, 1000); }
}
function zeigeAlles() { zeigeSchirme(); zeigeFolien(); zeigeErinnerungen(); zeigeKalender(); zeigeBilder(); zeigeGeraet(); zeigeDivoom(); }

// ---------- Zwei Bildschirme ----------
function zeigeSchirme() {
  const zwei = Z.schirme.length > 1;
  $("#schirme").hidden = !zwei;
  $("#schirme").replaceChildren(...Z.schirme.map((_, i) => el("button", {type: "button", "aria-pressed": String(i + 1 === schirm), onclick: () => wechsle(i + 1)}, schirmName(i + 1))));
  $("#f-name").hidden = !zwei; $("#pop-wo").hidden = !zwei;
  $("#pop-wo").textContent = `Diese Einstellung gilt für „${schirmName(schirm)}“. Die Erinnerungen selbst gelten für beide Bildschirme.`;
  $("#k-zwei").hidden = schirm === 1; $("#f-geraet").hidden = $("#d-pixoo").hidden = schirm !== 1;
  document.querySelectorAll(".nur-pixoo").forEach(e => { e.hidden = schirm !== 1; });
  $("#hell").min = $("#nacht-hell").min = schirm === 1 ? 1 : 5;   // dunkler kann der iDotMatrix nicht
}
const wechsle = versuche(async n => {
  const alt = schirm; schirm = n;
  try {
    const [z, s] = await Promise.all([api("GET", "zustand"), api("GET", "status")]);
    if (schirm !== n) return;
    Z = z; S = s; version = S.version; offen.clear(); await zeichne(); zeigeAlles();
    try { localStorage.setItem("schirm", n); } catch { /* egal */ }
  } catch (e) { schirm = alt; throw e; }
});
function zweiZeigen() {
  if (schirm === 1) return;
  $("#zwei-text").textContent = S.verbunden ? "Der ESP32 ist per WLAN mit dem Board und per Bluetooth mit dem Bildschirm verbunden." : S.fehler;
  $("#zwei-weg").hidden = S.verbunden;
}
$("#zwei-weg").onclick = versuche(async () => { await api("DELETE", "zwei"); await wechsle(1); });
$("#f-name").onsubmit = versuche(async e => { e.preventDefault(); await geraet({name: e.target.elements.name.value.trim()}); zeigeSchirme(); melde("Gespeichert"); });
function minis() {
  document.querySelectorAll(".mini img").forEach(i => { i.src = mitSchirm(`/api/folien/${i.closest("li").dataset.id}/bild.png?${Date.now()}`); });
}

// ---------- Folien ----------
const speichereFolien = versuche(async () => { try { Z = await api("PUT", "folien", Z.folien); } finally { zeigeFolien(); } });
function wahl(werte, wert, beiWechsel, name) {
  return el("select", {"aria-label": name, onchange: e => beiWechsel(e.target.value)},
    ...Object.entries(werte).map(([k, v]) => el("option", {value: k, selected: k === wert}, v)));
}
function ortFeld(f) {
  const liste = el("div", {className: "treffer", hidden: true});
  let uhr, nr = 0;
  const zu = () => { liste.hidden = true; feld.value = f.ort?.name ?? ""; };
  const feld = el("input", {value: f.ort?.name ?? "", placeholder: "Ort suchen", autocomplete: "off",
    onfocus: e => e.target.select(),
    onkeydown: e => { if (e.key === "Escape") zu(); if (e.key === "Enter") liste.querySelector("button")?.click(); },
    oninput: () => {
      clearTimeout(uhr); const q = feld.value.trim(), n = ++nr;
      if (q.length < 2) { liste.hidden = true; return; }
      uhr = setTimeout(versuche(async () => {
        const orte = await api("GET", "orte?q=" + encodeURIComponent(q));
        if (n !== nr) return;
        liste.replaceChildren(...(orte.length ? orte.map(o => el("button", {type: "button", onclick: () => {
          f.ort = {name: o.name, lat: o.lat, lon: o.lon, hoehe: o.hoehe}; speichereFolien();
        }}, o.name, el("small", {}, o.zusatz))) : [el("small", {style: "padding:10px"}, "Dort hat der DWD keine Station. Nimm den nächsten größeren Ort.")]));
        liste.hidden = false;
      }), 350);
    }});
  return el("div", {className: "ortsuche", onfocusout: e => { if (!e.currentTarget.contains(e.relatedTarget)) zu(); }}, el("label", {}, "Ort ", feld), liste);
}
const offen = new Set();   // aufgeklappte Folien
let zieht = false;
function kurzinfo(f) {
  const art = ANSICHT[f.typ]?.[f.ansicht];
  return [f.dauer + " Sek.", art, f.ort?.name.split(" (")[0]].filter(Boolean).join(", ");
}
function schiebe(id, um) {
  const i = Z.folien.findIndex(f => f.id === id), neu = i + um;
  if (neu < 0 || neu >= Z.folien.length) return;
  const [f] = Z.folien.splice(i, 1); Z.folien.splice(neu, 0, f);
  speichereFolien().then(() => $(`#folien li[data-id="${id}"] .griff`)?.focus());
}
// Ziehen mit Maus, Finger oder Stift. Die gezogene Folie bleibt im Dokument stehen, die Nachbarn ruecken um sie herum.
function ziehen(e, li) {
  if (e.button || zieht) return;
  e.preventDefault();
  const liste = $("#folien"), griff = e.currentTarget, ruhig = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const vorher = [...liste.children];
  let y = e.clientY, start = y + scrollY, bild;
  zieht = true; griff.focus({preventScroll: true}); griff.setPointerCapture(e.pointerId); li.classList.add("gezogen");
  const lege = () => {
    const weg = y + scrollY - start;
    li.style.transform = `translateY(${weg}px)`;
    const oben = li.offsetTop + weg, unten = oben + li.offsetHeight, v = li.previousElementSibling, n = li.nextElementSibling;
    const tausche = (nachbar, davor) => {
      const altLi = li.offsetTop, altN = nachbar.offsetTop;
      if (davor) li.after(nachbar); else li.before(nachbar);
      start += li.offsetTop - altLi;
      li.style.transform = `translateY(${y + scrollY - start}px)`;
      if (!ruhig) nachbar.animate([{transform: `translateY(${altN - nachbar.offsetTop}px)`}, {transform: "none"}], {duration: 140, easing: "ease-out"});
    };
    if (v && oben < v.offsetTop + v.offsetHeight / 2) { tausche(v, true); lege(); }
    else if (n && unten > n.offsetTop + n.offsetHeight / 2) { tausche(n, false); lege(); }
  };
  const rollen = () => {   // am Bildschirmrand mitscrollen
    const rand = 70, um = y < rand ? (y - rand) / 6 : y > innerHeight - rand ? (y - innerHeight + rand) / 6 : 0;
    if (um) { scrollBy(0, um); lege(); }
    bild = requestAnimationFrame(rollen);
  };
  const bewegt = m => { y = m.clientY; lege(); };
  const taste = t => { if (t.key === "Escape") ende(false); };
  const los = () => ende(true), ab = () => ende(false);
  function ende(gilt) {
    if (!zieht) return;
    zieht = false; cancelAnimationFrame(bild);
    griff.removeEventListener("pointermove", bewegt); griff.removeEventListener("pointerup", los);
    griff.removeEventListener("pointercancel", ab); removeEventListener("keydown", taste);
    li.classList.remove("gezogen"); li.style.transform = "";
    if (!gilt) return liste.replaceChildren(...vorher);
    const ids = [...liste.children].map(l => l.dataset.id);
    if (ids.some((id, i) => id !== Z.folien[i].id)) {
      Z.folien.sort((a, b) => ids.indexOf(a.id) - ids.indexOf(b.id));
      speichereFolien();
    }
  }
  griff.addEventListener("pointermove", bewegt); griff.addEventListener("pointerup", los);
  griff.addEventListener("pointercancel", ab); addEventListener("keydown", taste);
  rollen();
}
function zeigeFolien() {
  $("#folien").replaceChildren(...Z.folien.map((f, i) => {
    const name = titel(f), auf = offen.has(f.id);
    const felder = el("div", {className: "felder", id: "felder-" + f.id, hidden: !auf},
      el("label", {}, el("input", {type: "number", min: 3, max: 3600, value: f.dauer, "aria-label": "Dauer in Sekunden", onchange: e => {
        f.dauer = Math.min(3600, Math.max(3, Math.round(+e.target.value) || 10)); speichereFolien(); }}), "Sekunden"),
      ANSICHT[f.typ] && Object.keys(ANSICHT[f.typ]).length > 1 ? wahl(ANSICHT[f.typ], f.ansicht, v => { f.ansicht = v; speichereFolien(); }, "Ansicht") : null,
      f.typ === "wetter" || f.typ === "warnung" ? ortFeld(f) : null,
      f.typ === "wetter" ? el("label", {}, el("input", {type: "checkbox", checked: f.ort_zeigen !== false,
        onchange: e => { f.ort_zeigen = e.target.checked; speichereFolien(); }}), "Ortsname auf dem Display") : null,
      ["kalender", "erinnerungen", "warnung"].includes(f.typ) ? el("label", {}, el("input", {type: "checkbox", checked: f.leer_ueberspringen,
        onchange: e => { f.leer_ueberspringen = e.target.checked; speichereFolien(); }}), "Überspringen, wenn nichts ansteht") : null,
      el("button", {className: "weg", onclick: () => { Z.folien.splice(Z.folien.indexOf(f), 1); offen.delete(f.id); speichereFolien(); }}, "Entfernen"),
      el("p", {className: "quelle", hidden: true}));
    const li = el("li", {className: f.aktiv ? "" : "aus", "data-id": f.id},
      el("button", {className: "griff", title: "Ziehen zum Verschieben", "aria-label": `${name} verschieben, Platz ${i + 1} von ${Z.folien.length}. Pfeiltasten hoch und runter.`,
        onpointerdown: e => ziehen(e, li),
        onkeydown: e => { const um = {ArrowUp: -1, ArrowDown: 1}[e.key]; if (um && !zieht) { e.preventDefault(); schiebe(f.id, um); } }}),
      el("button", {className: "mini", title: "Jetzt zeigen", "aria-label": name + " jetzt zeigen",
        onclick: versuche(() => api("POST", `folien/${f.id}/zeigen`))}, el("img", {alt: "", draggable: false, src: mitSchirm(`/api/folien/${f.id}/bild.png?${Date.now()}`)})),
      el("div", {className: "kopf"},
        el("div", {className: "titel"}, name, el("small", {}, kurzinfo(f))),
        el("label", {className: "haken", title: "In der Diashow anzeigen"}, el("input", {type: "checkbox", checked: f.aktiv, "aria-label": name + " in der Diashow anzeigen",
          onchange: e => { f.aktiv = e.target.checked; speichereFolien(); }})),
        el("button", {"aria-expanded": String(auf), "aria-controls": "felder-" + f.id, "aria-label": name + " einstellen", onclick: e => {
          const jetzt = !offen.has(f.id); jetzt ? offen.add(f.id) : offen.delete(f.id);
          felder.hidden = !jetzt; e.currentTarget.setAttribute("aria-expanded", jetzt); e.currentTarget.textContent = jetzt ? "Schließen" : "Einstellen";
        }}, auf ? "Schließen" : "Einstellen")),
      el("p", {className: "fehler", hidden: true}), felder);
    return li;
  }));
  if (S) fehlerZeigen();
}
document.querySelectorAll("[data-neu]").forEach(b => b.onclick = () => {
  const typ = b.dataset.neu, vorher = Z.folien.find(f => (f.typ === "wetter" || f.typ === "warnung") && f.ort);
  Z.folien.push({id: "", typ, aktiv: true, dauer: 10, ansicht: Object.keys(ANSICHT[typ])[0] ?? "",
    ort: typ === "wetter" || typ === "warnung" ? vorher?.ort ?? null : null, leer_ueberspringen: typ === "erinnerungen" || typ === "warnung"});
  speichereFolien().then(() => {   // neue Folie gleich aufklappen
    const id = Z.folien.at(-1)?.id;
    if (id) { offen.add(id); zeigeFolien(); $("#folien").lastElementChild.scrollIntoView({block: "nearest"}); }
  });
});

// ---------- Bilder ----------
const zurSchau = versuche(async (typ, ansicht, name = "") => {
  Z.folien.push({id: "", typ, aktiv: true, dauer: 10, ansicht, name, ort: null, leer_ueberspringen: typ === "bild" && ansicht === "alle"});
  try { Z = await api("PUT", "folien", Z.folien); melde("Zur Diashow hinzugefügt"); } catch (e) { Z.folien.pop(); throw e; } finally { zeigeFolien(); }
});
function zeigeBilder() {
  $("#m-alle").disabled = !Z.medien.length;
  $("#m-liste").replaceChildren(...(Z.medien.length ? Z.medien.map(m => el("li", {},
    el("img", {src: `/api/medien/${m.id}.gif`, alt: m.name, loading: "lazy"}), el("span", {className: "name", title: m.name}, m.name),
    el("button", {onclick: () => zurSchau("bild", m.id)}, "Zur Diashow"),
    el("button", {className: "weg", onclick: versuche(async () => { Z = await api("DELETE", "medien/" + m.id); zeigeBilder(); zeigeFolien(); })}, "Löschen")))
    : [el("li", {className: "leer"}, "Noch keine eigenen Bilder.")]));
}
$("#d-bereiche").append(...Object.entries(GALERIE).map(([k, v]) => el("button", {onclick: () => zurSchau("divoom", k)}, v)));
$("#b-zubild").onclick = () => tab("bilder");
$("#m-alle").onclick = () => zurSchau("bild", "alle");
$("#m-waehlen").onclick = () => $("#m-datei").click();
$("#m-datei").onchange = async e => {
  const dateien = [...e.target.files]; e.target.value = "";
  await mitKnopf($("#m-waehlen"), "Lädt hoch", async () => {
    for (const d of dateien) {
      let r;
      const name = d.name.replace(/\.[^.]+$/, "").slice(0, 60);
      try {
        r = await fetch(mitSchirm(`/api/medien?name=${encodeURIComponent(name)}&ganz=${$("#m-ganz").checked}`), {method: "POST", headers: {"Content-Type": "application/octet-stream"}, body: d});
      } catch { throw new Error("Hochladen hat nicht geklappt. Prüfe die Verbindung und die Größe (höchstens 20 MB)."); }
      const j = await r.json().catch(() => null);
      if (!r.ok) throw new Error(`${d.name}: ${j?.detail ?? "Fehler"}`);
      Z = j; zeigeBilder();
    }
  });
};

// ---------- Divoom ----------
function divoomKarte(b) {
  return el("li", {},
    el("img", {src: "/api/divoom/bild.gif?datei=" + encodeURIComponent(b.datei), alt: b.name, loading: "lazy",
      onerror: e => e.target.replaceWith(el("div", {className: "ohne"}, "Keine Vorschau"))}),
    el("span", {className: "name", title: b.name}, b.name),
    b.von ? el("span", {className: "info"}, "von " + b.von) : null,
    el("button", {onclick: () => zurSchau("divoom", "datei:" + b.datei, b.name)}, "Zur Diashow"));
}
let dSeite = 0, dLauf = 0, dKonto, dSuche = "";
async function galerieLaden(neu) {
  const n = ++dLauf;
  if (neu) { dSeite = 0; $("#d-bilder").replaceChildren(el("li", {className: "leer"}, "Lädt")); }
  $("#d-mehr").disabled = true;
  try {
    const l = await api("GET", `divoom/galerie?kategorie=${$("#d-kat").value}&neu=${$("#d-sort").value}&seite=${dSeite + 1}&suche=${encodeURIComponent(dSuche)}`);
    if (n !== dLauf) return;
    if (neu) $("#d-bilder").replaceChildren(...(l.length ? [] : [el("li", {className: "leer"}, dSuche ? `Nichts zu „${dSuche}“ gefunden. Englische Wörter bringen mehr Treffer.` : "Hier gibt es keine Bilder.")]));
    dSeite++; $("#d-bilder").append(...l.map(divoomKarte)); $("#d-mehr").hidden = l.length < 8;
  } catch (e) {
    if (n !== dLauf) return;
    if (neu) $("#d-bilder").replaceChildren(el("li", {className: "leer"}, e.message)); else melde(e.message);
  } finally { if (n === dLauf) $("#d-mehr").disabled = false; }
}
const zeigeDivoom = versuche(async () => {
  const k = Z.divoom?.benutzer ?? null;
  $("#f-divoom").hidden = !!k; $("#d-konto").hidden = !k; $("#d-wer").textContent = k ? "Angemeldet als " + k : "";
  if (k === dKonto || $("#t-divoom").hidden) return;
  dKonto = k;
  if (!$("#d-kat").options.length)
    $("#d-kat").append(...(await api("GET", "divoom/kategorien")).map(x => el("option", {value: x.id}, x.name)));
  await galerieLaden(true);
});
$("#d-kat").onchange = $("#d-sort").onchange = () => galerieLaden(true);
$("#d-mehr").onclick = () => galerieLaden(false);
function suchen(wort) {
  dSuche = wort; $("#d-suche").value = wort; $("#d-kat").hidden = !!wort; $("#d-zurueck").hidden = !wort; galerieLaden(true);
}
$("#f-suche").onsubmit = e => { e.preventDefault(); suchen($("#d-suche").value.trim()); };
$("#d-zurueck").onclick = () => suchen("");
$("#d-ab").onclick = versuche(async () => { Z = await api("DELETE", "divoom/konto"); zeigeDivoom(); });
$("#f-divoom").onsubmit = e => {
  e.preventDefault(); const f = e.target;
  mitKnopf($("button", f), "Meldet an", async () => { Z = await api("POST", "divoom/konto", Object.fromEntries(new FormData(f))); f.reset(); zeigeDivoom(); });
};
$("#d-laden").onclick = e => mitKnopf(e.target, "Lädt", async () => {
  const d = await api("GET", "divoom/meine");
  const teil = (t, l, leer) => [el("h3", {}, t), el("ul", {className: "galerie"}, ...(l.length ? l.map(divoomKarte) : [el("li", {className: "leer"}, leer)]))];
  $("#d-liste").replaceChildren(...teil("Mit Herz markiert", d.favoriten, "Noch nichts mit Herz markiert."), ...teil("Von mir hochgeladen", d.eigene, "Noch nichts hochgeladen."));
});
let uSeite = 0;
async function uhrenLaden(neu) {
  if (neu) { uSeite = 0; $("#u-liste").replaceChildren(); $("#u-mehr").hidden = true; }
  const art = $("#u-art").value; if (!art) return;
  const d = await api("GET", `divoom/uhren?art=${encodeURIComponent(art)}&seite=${uSeite + 1}`);
  if (art !== $("#u-art").value) return;
  uSeite++; $("#u-liste").append(...d.liste.map(u => el("li", {}, el("span", {className: "text"}, u.name),
    el("button", {onclick: () => zurSchau("divoom", "uhr:" + u.id, u.name)}, "Zur Diashow"))));
  $("#u-mehr").hidden = !d.liste.length || $("#u-liste").children.length >= d.gesamt;
}
$("#u-art").onfocus = versuche(async () => {
  if ($("#u-art").options.length < 2) $("#u-art").append(...(await api("GET", "divoom/uhren")).map(a => el("option", {value: a}, a)));
});
$("#u-art").onchange = versuche(() => uhrenLaden(true));
$("#u-mehr").onclick = versuche(() => uhrenLaden(false));

// ---------- Erinnerungen ----------
function wann(e) {
  const d = new Date(e.zeit);
  return d.toLocaleString("de-DE", {weekday: "short", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit"}) +
    (e.wiederholung !== "keine" ? ", " + REGEL[e.wiederholung] : "");
}
function formLeeren() {
  bearbeite = null; const f = $("#f-er"); f.reset();
  const d = new Date((S?.zeit ?? new Date().toISOString().slice(0, 16)) + ":00"); d.setHours(d.getHours() + 1, 0, 0, 0);
  const z = n => String(n).padStart(2, "0");
  f.zeit.value = `${d.getFullYear()}-${z(d.getMonth() + 1)}-${z(d.getDate())}T${z(d.getHours())}:00`;
  $("#er-speichern").textContent = "Erinnerung anlegen"; $("#er-abbruch").hidden = true;
}
function zeigeErinnerungen() {
  const l = [...Z.erinnerungen].sort((a, b) => a.erledigt - b.erledigt || a.zeit.localeCompare(b.zeit));
  $("#er-liste").replaceChildren(...(l.length ? l.map(e => el("li", {className: e.erledigt ? "fertig" : ""},
    el("span", {className: "text"}, e.text, el("span", {className: "wann" + (!e.erledigt && S && e.zeit < S.zeit ? " spaet" : "")}, wann(e))),
    el("button", {onclick: versuche(async () => { Z = await api("POST", `erinnerungen/${e.id}/erledigt`); zeigeErinnerungen(); })},
      e.erledigt ? "Wieder öffnen" : "Erledigt"),
    el("button", {onclick: () => {
      const f = $("#f-er"); bearbeite = e.id; f.text.value = e.text; f.zeit.value = e.zeit; f.wiederholung.value = e.wiederholung;
      $("#er-speichern").textContent = "Änderung speichern"; $("#er-abbruch").hidden = false; f.text.focus();
    }}, "Ändern"),
    el("button", {className: "weg", onclick: versuche(async () => { Z = await api("DELETE", "erinnerungen/" + e.id); if (bearbeite === e.id) formLeeren(); zeigeErinnerungen(); })}, "Löschen")))
    : [el("li", {className: "leer"}, "Noch keine Erinnerungen. Leg oben die erste an.")]));
}
$("#f-er").onsubmit = versuche(async e => {
  e.preventDefault(); const f = $("#f-er");
  const d = {text: f.text.value, zeit: f.zeit.value, wiederholung: f.wiederholung.value};
  Z = await (bearbeite ? api("PUT", "erinnerungen/" + bearbeite, d) : api("POST", "erinnerungen", d));
  formLeeren(); zeigeErinnerungen();
});
$("#er-abbruch").onclick = formLeeren;
const popup = versuche(async () => {
  Z = await api("PUT", "popup", {aktiv: $("#pop-an").checked, dauer: Math.min(600, Math.max(5, +$("#pop-dauer").value || 30))});
  $("#pop-dauer").value = Z.popup.dauer;
});
$("#pop-an").onchange = $("#pop-dauer").onchange = popup;

// ---------- Kalender ----------
function zeigeKalender() {
  $("#testbox").hidden = Z.kalender.length > 0;
  $("#kal-liste").replaceChildren(...Z.kalender.map(k => el("div", {className: "kasten", "data-kal": k.id},
    el("div", {className: "kalkopf"}, el("h2", {}, k.name + (k.benutzer ? ` (${k.benutzer})` : "")),
      el("button", {className: "weg", onclick: versuche(async () => { Z = await api("DELETE", "kalender/" + k.id); zeigeKalender(); zeigeErinnerungen(); })}, k.typ === "test" ? "Entfernen" : "Trennen")),
    k.typ === "test" ? el("p", {className: "breit"}, "Beispiel-Termine und Beispiel-Erinnerungen. Sie verschwinden von selbst, sobald du deinen Apple Kalender verbindest.") : null,
    el("p", {className: "fehler", hidden: true}),
    ...(k.kalender ?? []).map(u => el("label", {className: "haken"}, el("input", {type: "checkbox", checked: u.aktiv, onchange: versuche(async e => {
      u.aktiv = e.target.checked; Z = await api("PUT", "kalender/" + k.id, {aktiv: k.kalender.filter(x => x.aktiv).map(x => x.url)});
    })}), el("span", {className: "punkt", style: "background:" + u.farbe}), u.name)))));
}
function fehlerZeigen() {
  const setze = (p, t) => { if (p) { p.hidden = !t; p.textContent = t || ""; } };
  document.querySelectorAll("[data-kal]").forEach(k => setze($(".fehler", k), S.kalender[k.dataset.kal]?.fehler));
  document.querySelectorAll("#folien li").forEach(l => {
    setze($(".fehler", l), S.wetter[l.dataset.id]);
    const q = S.wetterquelle[l.dataset.id]; setze($(".quelle", l), q);
  });
}
for (const [id, pfad] of [["#f-icloud", "kalender/icloud"], ["#f-link", "kalender/link"]])
  $(id).onsubmit = e => {
    e.preventDefault(); const f = e.target;
    mitKnopf($("button", f), "Prüfe", async () => { Z = await api("POST", pfad, Object.fromEntries(new FormData(f))); f.reset(); zeigeKalender(); zeigeErinnerungen(); melde("Kalender verbunden"); });
  };

$("#b-test").onclick = versuche(async () => { Z = await api("POST", "testeintraege"); zeigeKalender(); zeigeErinnerungen(); melde("Testeinträge angelegt"); });

// ---------- Geraet ----------
const geraet = async w => { Z = await api("PUT", "geraet", {...Z.pixoo, ...w}); zeigeGeraet(); };
function hellZeigen(w) { $("#hell-wert").textContent = w + " %"; $("#hell").style.setProperty("--anteil", w + "%"); }
function zeigeGeraet() {
  const p = Z.pixoo;
  $("#f-name").elements.name.value = schirmName(schirm); $("#f-geraet").ip.value = p.ip; $("#hell").value = p.helligkeit; hellZeigen(p.helligkeit);
  $("#warn").value = Z.warnung.popup;
  $("#anim").value = p.animation ?? "sofort"; $("#wetter-an").checked = p.wetter_bewegt ?? true;
  $("#nacht-an").checked = p.nacht.aktiv; $("#nacht-von").value = p.nacht.von; $("#nacht-bis").value = p.nacht.bis; nachtZeigen(p.nacht.art ?? "aus", p.nacht.helligkeit ?? 1);
  $("#pop-an").checked = Z.popup.aktiv; $("#pop-dauer").value = Z.popup.dauer;
}
$("#f-geraet").onsubmit = async e => {
  e.preventDefault();
  try { await geraet({ip: e.target.ip.value.trim()}); melde("Gespeichert"); }
  catch { melde("Das ist keine IP-Adresse aus deinem Heimnetz. Beispiel: 192.168.178.50"); }
};
$("#b-suchen").onclick = e => mitKnopf(e.target, "Suche", async () => {
  const g = await api("POST", "pixoo/suchen");
  $("#funde").replaceChildren(...(g.length ? g.map(x => el("button", {type: "button", onclick: versuche(async () => { await geraet({ip: x.ip}); $("#funde").replaceChildren(); })}, `${x.name} (${x.ip}) übernehmen`))
    : ["Nichts gefunden. Trag die IP-Adresse von Hand ein."]));
});
$("#warn").onchange = versuche(async e => { Z = await api("PUT", "warnung", {popup: e.target.value}); });
$("#anim").onchange = versuche(e => geraet({animation: e.target.value}));
$("#wetter-an").onchange = versuche(e => geraet({wetter_bewegt: e.target.checked}));
$("#hell").oninput = e => hellZeigen(e.target.value);
$("#hell").onchange = versuche(e => geraet({helligkeit: +e.target.value}));
function nachtZeigen(art, w) {
  $("#nacht-art").value = art; $("#nacht-regler").hidden = art !== "dunkel";
  $("#nacht-hell").value = w; $("#nacht-wert").textContent = w + " %"; { const min = +$("#nacht-hell").min; w = Math.max(min, w); $("#nacht-wert").textContent = w + " %"; $("#nacht-hell").style.setProperty("--anteil", (w - min) / (50 - min) * 100 + "%"); }
}
$("#nacht-hell").oninput = e => nachtZeigen("dunkel", e.target.value);
for (const id of ["#nacht-an", "#nacht-von", "#nacht-bis", "#nacht-art", "#nacht-hell"]) $(id).onchange = versuche(() => {
  if ($("#nacht-von").value && $("#nacht-bis").value) return geraet({nacht: {aktiv: $("#nacht-an").checked, von: $("#nacht-von").value, bis: $("#nacht-bis").value,
    art: $("#nacht-art").value, helligkeit: +$("#nacht-hell").value}});
});
$("#b-pause").onclick = versuche(() => api("PUT", "pause", {pause: !S.pause}));
$("#b-weiter").onclick = versuche(() => api("POST", "weiter"));

// ---------- Tabs ----------
// ---------- Updates ----------
let laedtUpdate = false;
function zeigeUpdate(u) {
  $("#up-text").textContent = (u.meldung ? u.meldung + " " : "") + (u.neu ? `Version ${u.neu.version} ist da. Du hast ${u.version}.` : `Du hast die neueste Version (${u.version}).`)
    + (u.neu && !u.moeglich ? " Der Knopf geht nur im Docker-Container." : "");
  $("#up-neu").hidden = !u.neu; $("#up-neu").textContent = u.neu?.text ?? "";
  $("#up-los").hidden = !u.neu || !u.moeglich; $("#up-los").textContent = "Update laden";
}
async function sucheUpdate(frisch) {
  if (laedtUpdate) return;
  try { zeigeUpdate(await api("GET", "update" + (frisch ? "?frisch=true" : ""))); }
  catch (e) { $("#up-text").textContent = `Du hast Version ${S?.programm ?? "?"}. ${e.message}`; }
}
$("#up-suche").onclick = () => mitKnopf($("#up-suche"), "Sucht", () => sucheUpdate(true));
$("#up-los").onclick = async () => {
  const vorher = S.programm, text = t => { $("#up-text").textContent = t; };
  laedtUpdate = true; $("#up-los").disabled = $("#up-suche").disabled = true;
  text("Lädt die neue Version. Das kann ein paar Minuten dauern.");
  try {
    await api("POST", "update", {});
    text("Das Board startet neu.");
    for (let i = 0; i < 90; i++) {
      await new Promise(f => setTimeout(f, 2000));
      const s = await fetch("/api/status").then(r => r.json()).catch(() => null);
      if (s && s.programm !== vorher) return location.reload();
      const u = i > 3 && s ? await fetch("/api/update").then(r => r.json()).catch(() => null) : null;
      if (u?.meldung) { zeigeUpdate(u); return; }
    }
    text("Das Board meldet sich nicht mit der neuen Version. Lade die Seite neu.");
  } catch (e) { text(e.message); }
  finally { laedtUpdate = false; $("#up-los").disabled = $("#up-suche").disabled = false; }
};
function tab(n) {
  document.querySelectorAll("nav button").forEach(b => b.setAttribute("aria-selected", b.dataset.tab === n));
  const an = $(`nav [data-tab=${n}]`), leiste = $("nav");
  leiste.scrollLeft = an.offsetLeft - leiste.offsetLeft - (leiste.clientWidth - an.offsetWidth) / 2;
  document.querySelectorAll("main section").forEach(s => { s.hidden = s.id !== "t-" + n; });
  try { history.replaceState(null, "", "#" + n); } catch { /* egal */ }
  if (n === "geraet") sucheUpdate(false);
  if (n === "divoom") { zeigeDivoom(); $("#u-art").onfocus(); }
}
document.querySelectorAll("nav button").forEach(b => b.onclick = () => tab(b.dataset.tab));

(async () => {
  try {
    Z = await api("GET", "zustand");
    try { if (Z.schirme.length > 1 && localStorage.getItem("schirm") === "2") { schirm = 2; Z = await api("GET", "zustand"); } } catch { schirm = 1; }
    S = await api("GET", "status");
  } catch (e) { melde(e.message); setTimeout(() => location.reload(), 4000); return; }
  const start = location.hash.slice(1);
  tab(["folien", "bilder", "divoom", "erinnerungen", "kalender", "geraet"].includes(start) ? start : Z.pixoo.ip || schirm === 2 ? "folien" : "geraet");
  zeigeAlles(); formLeeren(); status();
})();
