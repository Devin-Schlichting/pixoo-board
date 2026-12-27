"use strict";
const $ = (s, w = document) => w.querySelector(s);
const NAMEN = {wetter: "Wetter", kalender: "Kalender", uhr: "Uhr", warnung: "Unwetter", pegel: "Weser", bild: "Bild", divoom: "Divoom", himmel: "Himmel", countdown: "Countdown", jahr: "Woche und Jahr"};
const BEREICHE = {empfohlen: "Empfohlene Bilder", favoriten: "Meine Favoriten", abos: "Meine Abos", album: "Mein Album"};
const ANSICHT = {
  uhr: {"": "Digital", zeiger: "Zeiger", worte: "In Worten", wetter: "Mit Wetter", gross: "Groß"},
  wetter: {jetzt: "Heute", tage: "3 Tage", stunden: "Stündlich", wind: "Wind"}, himmel: {sonne: "Sonne", mond: "Mond"}, warnung: {},
  kalender: {heute: "Nur heute", morgen: "Nur morgen", zwei: "Heute und morgen", woche: "Ganze Woche", naechster: "Nächster Termin", monat: "Monat"},
  countdown: {feiertag: "Nächster Feiertag", weihnachten: "Weihnachten", silvester: "Silvester", ostern: "Ostern", wochenende: "Wochenende", eigen: "Eigenes Datum"}, jahr: {},
  pegel: {brake: "Kurve", countdown: "Countdown", latte: "Pegellatte"}};
// Was "Folie hinzufuegen" anbietet: [Typ, Ansicht, Name, falls er vom Namen der Ansicht abweicht]
const REGAL = {"Uhr": [["uhr", ""], ["uhr", "gross"], ["uhr", "zeiger"], ["uhr", "worte"], ["uhr", "wetter"]],
  "Wetter und Himmel": [["wetter", "jetzt"], ["wetter", "tage"], ["wetter", "stunden"], ["wetter", "wind"], ["warnung", "", "Unwetter"], ["himmel", "sonne"], ["himmel", "mond"]],
  "Kalender": [["kalender", "zwei"], ["kalender", "woche"], ["kalender", "naechster"], ["kalender", "monat"], ["countdown", "feiertag", "Countdown"], ["jahr", "", "Woche und Jahr"]],
  "Weser": [["pegel", "brake"], ["pegel", "countdown"], ["pegel", "latte"]]};
const PALETTE = {"": ["Standard", ""], weiss: ["Weiß", "#fff"], tuerkis: ["Türkis", "#3cdcbe"], blau: ["Blau", "#46aaff"], lila: ["Lila", "#aa78ff"], rosa: ["Rosa", "#ff6eaa"],
  rot: ["Rot", "#ff4646"], orange: ["Orange", "#ff8c28"], gelb: ["Gelb", "#ffc828"], gruen: ["Grün", "#5ad25a"]};
const ORTE = ["bildschirme", "galerie", "termine", "einstellungen"];
// Z[n] = Einstellungen, S[n] = aktueller Zustand von Bildschirm n (1 = Divoom, 2 = iDotMatrix)
let Z = {}, S = {}, schirm = 1, ort = "bildschirme", tick = 0, zieht = false;
const F = () => Z[schirm].folien;
const schirme = () => Z[1].schirme.map((_, i) => i + 1);
const schirmName = n => Z[1].schirme[n - 1] || (n === 1 ? "Divoom" : "iDotMatrix");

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
const mitSchirm = (p, n) => n === 1 ? p : p + (p.includes("?") ? "&" : "?") + "schirm=" + n;
async function api(methode, pfad, daten, n = 1) {
  let r;
  try {
    r = await fetch(mitSchirm("/api/" + pfad, n), {method: methode, headers: daten ? {"Content-Type": "application/json"} : {}, body: daten ? JSON.stringify(daten) : undefined});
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
async function ladeAlles() {
  const eins = await api("GET", "zustand"), neu = {1: eins};
  if (eins.schirme.length > 1) neu[2] = await api("GET", "zustand", null, 2);
  Z = neu; if (!Z[schirm]) schirm = 1;
}
// Nach Aenderungen, die beide Bildschirme betreffen
const allesNeu = async () => { await ladeAlles(); zeigeAlles(); };

// ---------- Regal mit den Bildschirmen ----------
class Geraet {
  constructor(n) {
    this.n = n; this.version = -1; this.nr = 0;
    this.leinwand = el("canvas", {width: 64, height: 64, role: "img"});
    this.knopf = el("button", {type: "button", className: "geraet", onclick: () => waehle(n)}, el("span", {className: "rahmen"}, this.leinwand), el("span", {className: "fuss"}));
  }
  async zeichne(s) {
    // Dunkler gestellte Bildschirme auch hier dunkler zeigen, aber immer erkennbar
    const p = Z[this.n].pixoo, hell = s.nacht === "dunkel" ? Math.min(p.helligkeit, p.nacht.helligkeit ?? 1) : p.helligkeit;
    this.leinwand.style.opacity = s.nacht === "aus" ? .12 : .35 + .65 * Math.sqrt(hell / 100);
    this.knopf.setAttribute("aria-label", schirmName(this.n) + " auswählen");
    if (s.version === this.version) return;
    const v = this.version = s.version, bild = new Image(); bild.src = mitSchirm("/api/bild.png?" + v, this.n);
    try { await bild.decode(); } catch { this.version = -1; return; }
    if (v !== this.version) return;
    clearInterval(this.lauf); this.bild = bild; this.nr = 0; this.male();
    if (bild.height > 64) this.lauf = setInterval(() => { this.nr = (this.nr + 1) % (this.bild.height / 64); this.male(); }, Math.max(40, s.tempo));
  }
  male() { this.leinwand.getContext("2d").drawImage(this.bild, 0, -64 * this.nr); }
}
let geraete = {};
function zeigeRegal() {
  for (const n of schirme()) geraete[n] ??= new Geraet(n);
  for (const n in geraete) if (!Z[n]) { clearInterval(geraete[n].lauf); delete geraete[n]; }
  if ($("#geraete").children.length !== schirme().length) $("#geraete").replaceChildren(...schirme().map(n => geraete[n].knopf));
  $("#schilder").replaceChildren(...schirme().map(n => el("button", {type: "button", "aria-pressed": String(n === schirm), onclick: () => waehle(n)}, schirmName(n))));
}
function waehle(n) {
  schirm = n; offen.clear(); $("#auswahl").hidden = true; $("#b-neu").setAttribute("aria-expanded", false);
  try { localStorage.setItem("schirm", n); } catch { /* egal */ }
  zeigeRegal(); zeigeFolien(); zeigePult(); zeigeStand();
}
function titel(f) {
  if (f.typ === "bild") return f.ansicht === "alle" ? "Eigene Bilder" : Z[1].medien.find(m => m.id === f.ansicht)?.name ?? "Gelöschtes Bild";
  if (f.typ === "divoom") return BEREICHE[f.ansicht] ?? f.name;
  return NAMEN[f.typ];
}
function stoerung(n) {
  const s = S[n];
  if (n === 1 && !s.ip) return "Trag unter „Einstellungen“ die IP-Adresse deines Pixoo ein.";
  return s.fehler ? (schirme().length > 1 ? schirmName(n) + ": " : "") + s.fehler : "";
}
function zeigeStand() {
  const s = S[schirm];
  $("#stand").textContent = s.fehler || schirm === 1 && !s.ip ? "Nicht verbunden" : !s.verbunden ? "Verbinde" :
    s.pause ? "Angehalten, zeigt seine eigene Uhr" : s.nacht === "aus" ? "Verbunden, nachts ausgeschaltet" : s.nacht ? "Verbunden, nachts abgedunkelt" : "Verbunden";
  $("#b-pause").textContent = s.pause ? "Fortsetzen" : "Anhalten"; $("#b-weiter").disabled = s.pause;
  $("#zwei-text").textContent = S[2] ? S[2].verbunden ? "Der ESP32 ist per WLAN mit LED Control und per Bluetooth mit dem Bildschirm verbunden." : S[2].fehler : "";
  $("#zwei-weg").hidden = !S[2] || S[2].verbunden;
  document.querySelectorAll("#folien li").forEach(li => {
    const f = F().find(x => x.id === li.dataset.id), an = f?.id === s.folie && !s.pause;
    if (!f) return;
    li.classList.toggle("laeuft", an);
    const t = an ? "Läuft gerade" + (s.seiten > 1 ? `, Seite ${s.seite + 1} von ${s.seiten}` : "") : kurzinfo(f), wo = $(".text span", li);
    if (wo.textContent !== t) wo.textContent = t;
    setze($(".fehler", li), s.wetter[f.id]); setze($(".quelle", li), s.wetterquelle[f.id]);
  });
}
const setze = (p, t) => { if (p) { p.hidden = !t; if (p.textContent !== (t || "")) p.textContent = t || ""; } };
async function status() {
  try {
    const eins = await api("GET", "status"), neu = {1: eins};
    if (eins.schirme > 1) neu[2] = await api("GET", "status", null, 2);
    // Wurde auf einem anderen Geraet etwas geaendert? Nicht mitten in eine Eingabe hinein neu laden.
    const anders = eins.schirme !== Z[1].schirme.length;
    if (anders || eins.stand > Z[1].stand && !zieht && !document.activeElement?.matches("input,select")) { await ladeAlles(); S = neu; zeigeAlles(); }
    S = neu;
    await Promise.all(schirme().map(n => S[n] && geraete[n]?.zeichne(S[n])));
    zeigeStand();
    const st = schirme().map(n => S[n] ? stoerung(n) : "").filter(Boolean);
    if ($("#stoerung").textContent !== st.join("")) $("#stoerung").replaceChildren(...st.map(t => el("p", {}, t)));
    if (tick++ % 8 === 0 && ort === "bildschirme") minis();
    if (tick % 60 === 0 && ort === "termine") zeigeTage();
    document.querySelectorAll("[data-kal]").forEach(k => setze($(".fehler", k), S[1].kalender[k.dataset.kal]?.fehler));
  } catch (e) { $("#stoerung").replaceChildren(el("p", {}, e.message)); }
  setTimeout(status, 1000);
}
function minis() {
  document.querySelectorAll("#folien .mini img").forEach(async img => {
    const id = img.closest("li").dataset.id;
    try {
      const r = await fetch(mitSchirm(`/api/folien/${id}/bild.${ruhig.matches ? "png" : "gif"}`, schirm)), marke = r.headers.get("etag"), alt = filme[id];
      // Nur bei einem neuen Bild tauschen, sonst faengt die Bewegung staendig von vorn an
      if (!r.ok || marke && alt?.marke === marke) return;
      const url = URL.createObjectURL(await r.blob());
      filme[id] = {marke, url}; img.src = url;
      if (alt) setTimeout(() => URL.revokeObjectURL(alt.url), 3000);
    } catch { /* beim naechsten Mal */ }
  });
}
const filme = {}, ruhig = matchMedia("(prefers-reduced-motion: reduce)");   // Folien-ID -> bewegte Vorschau

// ---------- Folien ----------
const LEER = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";
const offen = new Set();   // aufgeklappte Folien
const speichereFolien = async (n = schirm) => {
  try { Z[n] = await api("PUT", "folien", Z[n].folien, n); }
  catch (e) { melde(e.message); Z[n] = await api("GET", "zustand", null, n); }
  finally { if (n === schirm) zeigeFolien(); }
};
const kurzinfo = f => !f.aktiv ? "Ausgeschaltet" : [f.typ === "countdown" && f.ansicht === "eigen" ? f.name || "Datum fehlt noch" : ANSICHT[f.typ]?.[f.ansicht], f.typ === "warnung" && f.leer_ueberspringen ? "Nur bei Warnung" : "", f.dauer + " Sek."].filter(Boolean).join(", ");
function schiebe(id, um) {
  const i = F().findIndex(f => f.id === id), neu = i + um;
  if (neu < 0 || neu >= F().length) return;
  const [f] = F().splice(i, 1); F().splice(neu, 0, f);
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
    if (ids.some((id, i) => id !== F()[i].id)) {
      F().sort((a, b) => ids.indexOf(a.id) - ids.indexOf(b.id));
      speichereFolien();
    }
  }
  griff.addEventListener("pointermove", bewegt); griff.addEventListener("pointerup", los);
  griff.addEventListener("pointercancel", ab); addEventListener("keydown", taste);
  rollen();
}
const schalter = (an, text, beiWechsel, klasse = "schalten") => el("label", {className: klasse}, el("input", {type: "checkbox", checked: an, onchange: e => beiWechsel(e.target.checked)}), el("span", {}, text));
function zeigeFolien() {
  $("#laeuft").textContent = schirme().length > 1 ? `Das läuft auf „${schirmName(schirm)}“` : "Das läuft gerade";
  $("#folien").replaceChildren(...F().map((f, i) => {
    const name = titel(f), auf = offen.has(f.id), arten = Object.entries(ANSICHT[f.typ] ?? {});
    const felder = el("div", {className: "felder", id: "felder-" + f.id, hidden: !auf},
      el("label", {}, "Dauer in Sekunden", el("input", {type: "number", min: 3, max: 3600, value: f.dauer, onchange: e => { f.dauer = Math.min(3600, Math.max(3, Math.round(+e.target.value) || 10)); speichereFolien(); }})),
      arten.length > 1 ? el("label", {}, "Zeigt", el("select", {onchange: e => { f.ansicht = e.target.value; speichereFolien(); }}, ...arten.map(([k, v]) => el("option", {value: k, selected: k === f.ansicht}, v)))) : null,
      ...(f.typ === "countdown" && f.ansicht === "eigen" ? [
        el("label", {}, "Worauf?", el("input", {value: f.name ?? "", maxLength: 40, placeholder: "Urlaub", onchange: e => { f.name = e.target.value.trim(); speichereFolien(); }})),
        el("label", {}, "Wann?", el("input", {type: "date", value: f.datum ?? "", onchange: e => { f.datum = e.target.value; speichereFolien(); }})),
        schalter(!!f.jaehrlich, "Jedes Jahr wieder, zum Beispiel für Geburtstage", an => { f.jaehrlich = an; speichereFolien(); })] : []),
      ...(bunt(f) ? [farbwahl(f, "farbe_zahl", "Zahlen"), farbwahl(f, "farbe_text", "Schrift"),
        F().filter(bunt).length > 1 ? el("button", {type: "button", className: "still", onclick: () => { for (const x of F().filter(bunt)) { x.farbe_zahl = f.farbe_zahl ?? ""; x.farbe_text = f.farbe_text ?? ""; } speichereFolien().then(() => melde("Farben übernommen")); }}, "Farben für alle Folien übernehmen") : null] : []),
      f.typ === "wetter" && ["jetzt", "tage"].includes(f.ansicht) ? schalter(f.ort_zeigen !== false, "Ortsname auf dem Bildschirm", an => { f.ort_zeigen = an; speichereFolien(); }) : null,
      ["kalender", "warnung", "countdown"].includes(f.typ) || f.typ === "bild" && f.ansicht === "alle" ? schalter(f.leer_ueberspringen, "Überspringen, wenn es nichts zu zeigen gibt", an => { f.leer_ueberspringen = an; speichereFolien(); }) : null,
      el("button", {className: "still rot", onclick: () => { F().splice(F().indexOf(f), 1); offen.delete(f.id); speichereFolien(); }}, "Entfernen"),
      el("p", {className: "quelle leise", hidden: true}));
    const li = el("li", {className: f.aktiv ? "" : "aus", "data-id": f.id},
      el("div", {className: "vorn"},
        el("button", {className: "griff", title: "Ziehen zum Verschieben", "aria-label": `${name} verschieben, Platz ${i + 1} von ${F().length}. Pfeiltasten hoch und runter.`,
          onpointerdown: e => ziehen(e, li), onkeydown: e => { const um = {ArrowUp: -1, ArrowDown: 1}[e.key]; if (um && !zieht) { e.preventDefault(); schiebe(f.id, um); } }}),
        el("button", {className: "mini", title: "Jetzt zeigen", "aria-label": name + " jetzt zeigen", onclick: versuche(() => api("POST", `folien/${f.id}/zeigen`, null, schirm))}, el("img", {alt: "", draggable: false, src: filme[f.id]?.url ?? LEER})),
        el("div", {className: "text"}, el("b", {}, name), el("span", {}, kurzinfo(f))),
        el("button", {className: "still", "aria-expanded": String(auf), "aria-controls": "felder-" + f.id, "aria-label": name + " ändern", onclick: e => {
          const jetzt = !offen.has(f.id); jetzt ? offen.add(f.id) : offen.delete(f.id);
          felder.hidden = !jetzt; e.currentTarget.setAttribute("aria-expanded", jetzt); e.currentTarget.textContent = jetzt ? "Fertig" : "Ändern";
        }}, auf ? "Fertig" : "Ändern"),
        el("input", {type: "checkbox", checked: f.aktiv, "aria-label": name + " in der Diashow", onchange: e => { f.aktiv = e.target.checked; speichereFolien(); }})),
      el("p", {className: "fehler", hidden: true}), felder);
    return li;
  }));
  if (!F().length) $("#folien").append(el("li", {className: "leise"}, "Noch keine Folien. Solange läuft die Uhr."));
  if (S[schirm]) zeigeStand();
  if (ort === "bildschirme") minis();
}
const bunt = f => !["bild", "divoom", "warnung"].includes(f.typ);
$("#kacheln").append(...Object.entries(REGAL).flatMap(([gruppe, liste]) => [el("h3", {}, gruppe), el("div", {className: "kacheln"}, ...liste.map(([typ, ansicht, name]) => el("button", {type: "button", onclick: () => {
  $("#b-neu").click();
  F().push({id: "", typ, aktiv: true, dauer: 10, ansicht, ort: null, leer_ueberspringen: ["warnung", "countdown"].includes(typ) || ansicht === "naechster", ...neueFarben()});
  speichereFolien().then(() => { const id = F().at(-1)?.id; if (id) { offen.add(id); zeigeFolien(); $("#folien").lastElementChild.scrollIntoView({block: "nearest"}); } });
}}, el("img", {src: `vorlagen/${typ}${ansicht && "-" + ansicht}.gif`, alt: "", loading: "lazy"}), name ?? ANSICHT[typ][ansicht])))]),
  el("button", {type: "button", className: "still", onclick: () => { $("#b-neu").click(); geh("galerie"); }}, "Oder ein Bild aus der Galerie nehmen"));
// Haben alle Folien dieselben Farben, bekommt eine neue sie auch
function neueFarben() {
  const l = F().filter(bunt), gleich = k => l.length > 1 && l.every(f => (f[k] ?? "") === (l[0][k] ?? "")) ? l[0][k] ?? "" : "";
  return {farbe_zahl: gleich("farbe_zahl"), farbe_text: gleich("farbe_text")};
}
const farbwahl = (f, feld, name) => el("div", {className: "farben", role: "group", "aria-label": name}, el("span", {}, name), ...Object.entries(PALETTE).map(([k, [titel, c]]) =>
  el("button", {type: "button", className: "farbe" + (k ? "" : " keine"), style: c && "background:" + c, title: titel, "aria-label": titel, "aria-pressed": String((f[feld] ?? "") === k), onclick: () => { f[feld] = k; speichereFolien(); }})));
const klappe = (knopf, was) => { $(knopf).onclick = () => { const auf = $(was).hidden; $(was).hidden = !auf; $(knopf).setAttribute("aria-expanded", auf); }; };
klappe("#b-neu", "#auswahl"); klappe("#b-kal", "#kal-neu");

// ---------- Einstellungen des Bildschirms ----------
const geraet = async (w, n = schirm) => { Z[n] = await api("PUT", "geraet", {...Z[n].pixoo, ...w}, n); zeigePult(); };
const hellZeigen = w => { $("#hell").value = w; $("#hell-wert").textContent = w + " %"; $("#hell").style.setProperty("--anteil", w + "%"); };
const nachtZeigen = w => { $("#nacht-hell").value = w; $("#nacht-wert").textContent = +w ? w + " %" : "Aus"; $("#nacht-hell").style.setProperty("--anteil", w * 2 + "%"); };
function zeigePult() {
  const p = Z[schirm].pixoo, n = p.nacht;
  hellZeigen(p.helligkeit); $("#bewegt").checked = p.wetter_bewegt ?? true;
  $("#nacht-an").checked = n.aktiv; $("#nacht").hidden = !n.aktiv; $("#nacht-von").value = n.von; $("#nacht-bis").value = n.bis;
  nachtZeigen((n.art ?? "aus") === "aus" ? 0 : n.helligkeit ?? 1);
}
$("#hell").oninput = e => hellZeigen(e.target.value);
$("#hell").onchange = versuche(e => geraet({helligkeit: +e.target.value}));
$("#bewegt").onchange = versuche(e => geraet({wetter_bewegt: e.target.checked}));
$("#nacht-hell").oninput = e => nachtZeigen(e.target.value);
for (const id of ["#nacht-an", "#nacht-von", "#nacht-bis", "#nacht-hell"]) $(id).onchange = versuche(() => {
  const w = +$("#nacht-hell").value;
  if ($("#nacht-von").value && $("#nacht-bis").value) return geraet({nacht: {aktiv: $("#nacht-an").checked, von: $("#nacht-von").value, bis: $("#nacht-bis").value, art: w ? "dunkel" : "aus", helligkeit: Math.max(1, w)}});
});
$("#b-pause").onclick = versuche(() => api("PUT", "pause", {pause: !S[schirm].pause}, schirm));
$("#b-weiter").onclick = versuche(() => api("POST", "weiter", null, schirm));

// ---------- Galerie ----------
let quelle = "divoom", idmKat = "alltag", kategorien, wort = "", seite = 0, lauf = 0, gefuellt = "";
const QUELLEN = {divoom: "Divoom", idm: "iDotMatrix", eigene: "Eigene"};
/** Knoepfe, die ein Bild auf einen Bildschirm legen oder wieder wegnehmen */
function ziele(typ, ansicht, name, nur) {
  const kasten = el("div", {className: "ziele"});
  const male = () => kasten.replaceChildren(...(nur ?? schirme()).map(n => {
    const an = Z[n].folien.some(f => f.typ === typ && f.ansicht === ansicht), wo = nur ? name : schirmName(n);
    return el("button", {type: "button", className: "pille", "aria-pressed": String(an), title: an ? `Von „${schirmName(n)}“ entfernen` : `Auf „${schirmName(n)}“ zeigen`, onclick: async () => {
      if (an) Z[n].folien = Z[n].folien.filter(f => !(f.typ === typ && f.ansicht === ansicht));
      else Z[n].folien.push({id: "", typ, aktiv: true, dauer: 10, ansicht, name: name.slice(0, 60), ort: null, leer_ueberspringen: ansicht === "alle"});
      await speichereFolien(n); male();
    }}, nur ? wo : (an ? "Auf " : "+ ") + wo);
  }));
  male(); return kasten;
}
const karte = (bild, name, von, z, ...mehr) => el("li", {}, el("div", {className: "bild"}, bild), el("span", {className: "name", title: name}, name), el("span", {className: "von"}, von), z, ...mehr);
const eigene = () => [...Z[1].medien].reverse().map(m =>
  karte(el("img", {src: `/api/medien/${m.id}.gif`, alt: "", loading: "lazy"}), m.name, "Eigenes Bild", ziele("bild", m.id, m.name),
    el("button", {className: "still rot", onclick: versuche(async () => { await api("DELETE", "medien/" + m.id); await allesNeu(); })}, "Löschen")));
const online = b => karte(el("img", {src: "/api/divoom/bild.gif?datei=" + encodeURIComponent(b.datei), alt: "", loading: "lazy", onerror: e => e.target.replaceWith(el("div", {className: "ohne"}, "Keine Vorschau"))}),
  b.name, b.von ? "von " + b.von : "Divoom", ziele("divoom", "datei:" + b.datei, b.name));
const pillen = (wo, liste, aktiv, beiKlick) => $(wo).replaceChildren(...liste.map(([k, v]) => el("button", {type: "button", className: "pille", "aria-pressed": String(k === aktiv), onclick: () => beiKlick(k)}, v)));
async function zeigeGalerie() {
  gefuellt = JSON.stringify([Z[1].medien, Z[1].divoom, schirme().map(schirmName)]);
  pillen("#quelle", Object.entries(QUELLEN), quelle, k => { quelle = k; zeigeGalerie(); });
  for (const k in QUELLEN) $("#g-" + k).hidden = k !== quelle;
  $("#bilder").replaceChildren(); $("#d-mehr").hidden = true; $("#g-ziffer").hidden = true; seite = 0;
  const n = ++lauf; setze($("#g-hinweis"), "");
  if (quelle === "eigene") {
    $("#m-alle").replaceChildren(...(Z[1].medien.length > 1 ? [el("b", {}, "Alle eigenen abwechselnd zeigen:"), ziele("bild", "alle", "Eigene Bilder")] : []));
    $("#bilder").append(...eigene());
    return setze($("#g-hinweis"), Z[1].medien.length ? "" : "Noch keine eigenen Bilder. Es gehen GIF, PNG, JPG und WebP.");
  }
  try { kategorien ??= await api("GET", "divoom/kategorien"); }
  catch (e) { if (n === lauf) setze($("#g-hinweis"), e.message); return; }
  if (n !== lauf) return;
  if (quelle === "idm") pillen("#g-idm", kategorien.idm.map(k => [k.id, k.name]), idmKat, k => { idmKat = k; zeigeGalerie(); });
  else {
    if (!$("#d-kat").options.length) $("#d-kat").append(...kategorien.divoom.map(k => el("option", {value: k.id, selected: k.id === 18}, k.name)), el("option", {value: "meine"}, "Meine Bilder aus der Divoom-App"), el("option", {value: "ziffer"}, "Zifferblätter"));
    const kat = $("#d-kat").value;
    $("#d-kat").hidden = !!wort; $("#d-sort").hidden = !wort && ["meine", "ziffer"].includes(kat);
    if (!wort && kat === "ziffer") { $("#g-ziffer").hidden = false; return zeigeZiffer(); }
  }
  await mehrOnline();
}
async function mehrOnline() {
  const n = ++lauf, kat = wort ? "18" : $("#d-kat").value; $("#d-mehr").disabled = true; setze($("#g-hinweis"), "Lädt");
  try {
    const l = quelle === "idm" ? await api("GET", `idm/galerie?kategorie=${idmKat}&seite=${seite + 1}`)
      : kat === "meine" ? await api("GET", "divoom/meine").then(d => [...d.favoriten, ...d.eigene])
      : await api("GET", `divoom/galerie?kategorie=${kat}&neu=${$("#d-sort").value}&seite=${seite + 1}&suche=${encodeURIComponent(wort)}`);
    if (n !== lauf) return;
    seite++; $("#bilder").append(...l.map(online)); $("#d-mehr").hidden = quelle === "divoom" && kat === "meine" || l.length < 8;
    setze($("#g-hinweis"), $("#bilder").children.length ? "" : quelle === "divoom" && wort ? `Nichts zu „${wort}“ gefunden. Englische Wörter bringen mehr Treffer.` : "Hier gibt es keine Bilder.");
  } catch (e) { if (n === lauf) setze($("#g-hinweis"), e.message); }
  finally { if (n === lauf) $("#d-mehr").disabled = false; }
}
$("#d-mehr").onclick = mehrOnline;
$("#d-kat").onchange = $("#d-sort").onchange = () => zeigeGalerie();
let tippt;
const suche = () => { clearTimeout(tippt); const neu = $("#wort").value.trim(); if (neu === wort) return; wort = neu; zeigeGalerie(); };
$("#wort").oninput = () => { clearTimeout(tippt); tippt = setTimeout(suche, 500); };
$("#g-divoom").onsubmit = e => { e.preventDefault(); suche(); };
let uSeite = 0;
const zifferKnopf = (ansicht, name) => ziele("divoom", ansicht, name, [1]);
const zeigeZiffer = versuche(async () => {
  $("#u-bereiche").replaceChildren(...Object.entries(BEREICHE).map(([k, v]) => zifferKnopf(k, v)));
  if ($("#u-art").options.length < 2) $("#u-art").append(...(await api("GET", "divoom/uhren")).map(a => el("option", {value: a}, a)));
});
async function uhrenLaden(neu) {
  if (neu) { uSeite = 0; $("#u-liste").replaceChildren(); $("#u-mehr").hidden = true; }
  const art = $("#u-art").value; if (!art) return;
  const d = await api("GET", `divoom/uhren?art=${encodeURIComponent(art)}&seite=${uSeite + 1}`);
  if (art !== $("#u-art").value) return;
  uSeite++; $("#u-liste").append(...d.liste.map(u => zifferKnopf("uhr:" + u.id, u.name)));
  $("#u-mehr").hidden = !d.liste.length || $("#u-liste").children.length >= d.gesamt;
}
$("#u-art").onchange = versuche(() => uhrenLaden(true)); $("#u-mehr").onclick = versuche(() => uhrenLaden(false));
$("#m-waehlen").onclick = () => $("#m-datei").click();
$("#m-datei").onchange = async e => {
  const dateien = [...e.target.files]; e.target.value = "";
  await mitKnopf($("#m-waehlen"), "Lädt hoch", async () => {
    try {
      for (const d of dateien) {
        let r;
        try {
          r = await fetch(`/api/medien?name=${encodeURIComponent(d.name.replace(/\.[^.]+$/, "").slice(0, 60))}&ganz=${$("#m-ganz").checked}`, {method: "POST", headers: {"Content-Type": "application/octet-stream"}, body: d});
        } catch { throw new Error("Hochladen hat nicht geklappt. Prüfe die Verbindung und die Größe (höchstens 20 MB)."); }
        const j = await r.json().catch(() => null);
        if (!r.ok) throw new Error(`${d.name}: ${j?.detail ?? "Fehler"}`);
      }
    } finally { await ladeAlles(); quelle = "eigene"; zeigeGalerie(); }
  });
};

// ---------- Termine ----------
const zeigeTage = versuche(async () => {
  const heute = S[1]?.zeit?.slice(0, 10), tage = (await api("GET", "termine")).filter(t => t.liste.length);
  $("#tage").replaceChildren(...tage.map(t => {
    const d = new Date(t.datum + "T12:00"), weit = heute ? Math.round((d - new Date(heute + "T12:00")) / 864e5) : 9;
    return el("div", {className: "tag"},
      el("h3", {}, ["Heute", "Morgen"][weit] ?? d.toLocaleDateString("de-DE", {weekday: "long"}), el("span", {}, d.toLocaleDateString("de-DE", weit < 2 ? {weekday: "long", day: "2-digit", month: "2-digit"} : {day: "numeric", month: "long"}))),
      el("ul", {}, ...t.liste.map(e => el("li", {}, el("span", {className: "punkt", style: "background:" + e.farbe}), el("span", {className: "zeit"}, e.zeit || "Ganztägig"), el("span", {}, e.titel)))));
  }));
  if (!tage.length) $("#tage").append(el("p", {}, Z[1].kalender.length ? "In den nächsten sieben Tagen steht nichts an." : "Verbinde einen Kalender, dann stehen hier deine nächsten Termine."));
});
function zeigeKalender() {
  const l = Z[1].kalender;
  $("#testbox").hidden = l.length > 0;
  if (!l.length) { $("#kal-neu").hidden = false; $("#b-kal").setAttribute("aria-expanded", true); }
  $("#quellen").replaceChildren(...l.map(k => el("div", {className: "teil", "data-kal": k.id},
    el("div", {className: "wer"}, el("b", {}, k.name), el("button", {className: "still rot", onclick: versuche(async () => { await api("DELETE", "kalender/" + k.id); await allesNeu(); })}, k.typ === "test" ? "Entfernen" : "Trennen")),
    el("p", {className: "leise"}, k.benutzer ?? (k.typ === "test" ? "Beispiele. Sie verschwinden, sobald du deinen Apple Kalender verbindest." : "Über einen Link")),
    el("p", {className: "fehler", hidden: true}),
    ...(k.kalender ?? []).map(u => el("label", {className: "schalten"}, el("span", {}, u.name), el("input", {type: "checkbox", checked: u.aktiv, onchange: versuche(async e => {
      u.aktiv = e.target.checked; await api("PUT", "kalender/" + k.id, {aktiv: k.kalender.filter(x => x.aktiv).map(x => x.url)}); setTimeout(zeigeTage, 2500);
    })}))))));
}
for (const [id, pfad] of [["#f-icloud", "kalender/icloud"], ["#f-link", "kalender/link"]]) $(id).onsubmit = e => {
  e.preventDefault(); const f = e.target;
  mitKnopf($("button", f), "Prüfe", async () => { await api("POST", pfad, Object.fromEntries(new FormData(f))); f.reset(); $("#b-kal").click(); await allesNeu(); setTimeout(zeigeTage, 3000); melde("Kalender verbunden"); });
};
$("#b-test").onclick = versuche(async () => { await api("POST", "testeintraege"); $("#b-kal").click(); await allesNeu(); setTimeout(zeigeTage, 1500); });

// ---------- Einstellungen ----------
function zeigeEinstellungen() {
  $("#ort").replaceChildren(ortFeld());
  const p = Z[1].pixoo, f = $("#f-eins").elements;
  f.name.value = schirmName(1); f.ip.value = p.ip; $("#anim").value = p.animation ?? "sofort";
  $("#f-zwei").hidden = !Z[2]; if (Z[2]) $("#f-zwei").elements.name.value = schirmName(2);
  const k = Z[1].divoom?.benutzer; $("#d-an").hidden = !!k; $("#d-konto").hidden = !k; $("#d-wer").textContent = k ? "Angemeldet als " + k : "";
}
function ortFeld() {
  const liste = el("div", {className: "treffer", hidden: true}), name = Z[1].ort?.name ?? "";
  let uhr, nr = 0;
  const zu = () => { liste.hidden = true; feld.value = name; };
  const feld = el("input", {value: name, placeholder: "Ort suchen", autocomplete: "off", "aria-label": "Ort für Wetter und Warnungen", onfocus: e => e.target.select(),
    onkeydown: e => { if (e.key === "Escape") zu(); if (e.key === "Enter") liste.querySelector("button")?.click(); },
    oninput: () => {
      clearTimeout(uhr); const q = feld.value.trim(), n = ++nr;
      if (q.length < 2) { liste.hidden = true; return; }
      uhr = setTimeout(versuche(async () => {
        const orte = await api("GET", "orte?q=" + encodeURIComponent(q));
        if (n !== nr) return;
        liste.replaceChildren(...(orte.length ? orte.map(o => el("button", {type: "button", onclick: versuche(async () => {
          await api("PUT", "ort", {name: o.name, lat: o.lat, lon: o.lon, hoehe: o.hoehe}); await allesNeu(); melde("Ort geändert");
        })}, o.name, el("small", {}, o.zusatz))) : [el("small", {style: "padding:10px 14px"}, "Dort hat der DWD keine Station. Nimm den nächsten größeren Ort.")]));
        liste.hidden = false;
      }), 350);
    }});
  return el("div", {className: "ortsuche", onfocusout: e => { if (!e.currentTarget.contains(e.relatedTarget)) zu(); }}, feld, liste);
}
const umbenannt = () => { zeigeAlles(); melde("Gespeichert"); };
const nameAus = (f, n) => { const w = f.elements.name.value.trim(); return w === (n === 1 ? "Divoom" : "iDotMatrix") ? "" : w; };
$("#f-eins").onsubmit = async e => {
  e.preventDefault(); const f = e.target;
  try { await geraet({ip: f.elements.ip.value.trim(), name: nameAus(f, 1)}, 1); await ladeAlles(); umbenannt(); }
  catch { melde("Das ist keine IP-Adresse aus deinem Heimnetz. Beispiel: 192.168.178.50"); }
};
$("#f-zwei").onsubmit = versuche(async e => { e.preventDefault(); await geraet({name: nameAus(e.target, 2)}, 2); await ladeAlles(); umbenannt(); });
$("#zwei-weg").onclick = versuche(async () => { await api("DELETE", "zwei"); schirm = 1; await allesNeu(); });
$("#anim").onchange = versuche(e => geraet({animation: e.target.value}, 1));
$("#b-suchen").onclick = e => mitKnopf(e.target, "Sucht", async () => {
  const g = await api("POST", "pixoo/suchen");
  $("#funde").replaceChildren(...(g.length ? g.map(x => el("button", {type: "button", onclick: versuche(async () => { await geraet({ip: x.ip}, 1); $("#funde").replaceChildren(); zeigeEinstellungen(); })}, `${x.name} (${x.ip}) übernehmen`)) : ["Nichts gefunden. Trag die IP-Adresse von Hand ein. Sie steht in der Divoom-App."]));
});
$("#d-ab").onclick = versuche(async () => { await api("DELETE", "divoom/konto"); await allesNeu(); });
$("#f-divoom").onsubmit = e => { e.preventDefault(); const f = e.target; mitKnopf($("button", f), "Meldet an", async () => { await api("POST", "divoom/konto", Object.fromEntries(new FormData(f))); f.reset(); await allesNeu(); }); };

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
  catch (e) { $("#up-text").textContent = `Du hast Version ${S[1]?.programm ?? "?"}. ${e.message}`; }
}
$("#up-suche").onclick = () => mitKnopf($("#up-suche"), "Sucht", () => sucheUpdate(true));
$("#up-los").onclick = async () => {
  const vorher = S[1].programm, text = t => { $("#up-text").textContent = t; };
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

// ---------- Bereiche ----------
function zeigeAlles() {
  zeigeRegal(); zeigeFolien(); zeigePult(); zeigeKalender(); zeigeEinstellungen();
  if (ort === "termine") zeigeTage();
  if (ort === "galerie" && gefuellt !== JSON.stringify([Z[1].medien, Z[1].divoom, schirme().map(schirmName)])) zeigeGalerie();
}
function geh(n, merken = true) {
  ort = n; scrollTo(0, 0);
  document.querySelectorAll("nav button").forEach(b => b.dataset.ort === n ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"));
  for (const o of ORTE) $("#o-" + o).hidden = o !== n;
  $("#regal").hidden = n !== "bildschirme";
  document.body.dataset.ort = n;
  if (merken) try { history.replaceState(null, "", "#" + n); } catch { /* egal */ }
  if (n === "bildschirme") minis();
  if (n === "galerie") zeigeGalerie();
  if (n === "termine") zeigeTage();
  if (n === "einstellungen") sucheUpdate(false);
}
document.querySelectorAll("nav button").forEach(b => b.onclick = () => geh(b.dataset.ort));

(async () => {
  try {
    await ladeAlles();
    try { if (Z[2] && localStorage.getItem("schirm") === "2") schirm = 2; } catch { /* egal */ }
    for (const n of schirme()) S[n] = await api("GET", "status", null, n);
  } catch (e) { melde(e.message); setTimeout(() => location.reload(), 4000); return; }
  const start = location.hash.slice(1);
  zeigeAlles(); geh(ORTE.includes(start) ? start : Z[1].pixoo.ip || Z[2] ? "bildschirme" : "einstellungen");
  status();
})();
