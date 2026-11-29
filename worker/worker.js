// OpenCopack claims + team admin Worker (api.opencopack.com).
// Storage: D1 (binding DB). Team notifications: Cloudflare send_email (binding EMAIL). Claimant confirmation links: Resend API (RESEND_API_KEY).
// Never log personal data. Secrets: SIGNING_KEY, ADMIN_TOKEN_HASH, AGENT_TOKENS, TURNSTILE_SECRET (opt), RESEND_API_KEY (opt).
import { EmailMessage } from "cloudflare:email";

const STATUSES = ["new", "verified", "manual-review", "approved", "rejected", "applied", "removed"];
const ROLES = ["mogul", "gauge", "spine", "kraft", "route", "seal", "trace"];
const CHANGE_TYPES = { corrections: "Correct details", remove: "Remove listing", "add-details": "Add details" };
const FREE_MAIL = new Set(("gmail.com googlemail.com yahoo.com ymail.com rocketmail.com outlook.com hotmail.com live.com msn.com " +
  "aol.com icloud.com me.com mac.com proton.me protonmail.com pm.me gmx.com gmx.net mail.com zoho.com yandex.com yandex.ru " +
  "comcast.net att.net sbcglobal.net verizon.net bellsouth.net cox.net charter.net earthlink.net frontier.com windstream.net " +
  "centurylink.net q.com juno.com netzero.net optonline.net roadrunner.com rr.com fastmail.com hey.com tutanota.com " +
  "duck.com mailinator.com yahoo.co.uk hotmail.co.uk live.ca yahoo.ca").split(/\s+/));
const DAY = 86400;

// ---------- helpers ----------
const enc = new TextEncoder();
const b64u = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const b64uStr = (s) => b64u(enc.encode(s));
const unb64uStr = (s) => { s = s.replace(/-/g, "+").replace(/_/g, "/"); while (s.length % 4) s += "="; return new TextDecoder().decode(Uint8Array.from(atob(s), (c) => c.charCodeAt(0))); };
const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
async function sha256hex(s) { return hex(await crypto.subtle.digest("SHA-256", enc.encode(s))); }
async function hmac(env, s) {
  const key = await crypto.subtle.importKey("raw", enc.encode(env.SIGNING_KEY), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return b64u(await crypto.subtle.sign("HMAC", key, enc.encode(s)));
}
function safeEq(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let d = 0; for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i); return d === 0;
}
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const nowIso = () => new Date().toISOString();
const randId = (n = 12) => b64u(crypto.getRandomValues(new Uint8Array(n)));
function et(iso) {
  if (!iso) return "";
  try {
    return new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", year: "numeric", month: "short", day: "numeric",
      hour: "numeric", minute: "2-digit", timeZoneName: "short" }).format(new Date(iso));
  } catch { return iso; }
}
const clip = (v, n) => (typeof v === "string" ? v.trim().slice(0, n) : "");

const BASE_HEADERS = {
  "X-Robots-Tag": "noindex, nofollow, noarchive",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
  "Strict-Transport-Security": "max-age=31536000",
  "Cache-Control": "no-store",
};
function json(data, status = 200, extra = {}) {
  return new Response(JSON.stringify(data, null, 2), { status, headers: { ...BASE_HEADERS, "Content-Type": "application/json; charset=utf-8", ...extra } });
}
function html(body, status = 200, extra = {}) {
  return new Response(body, { status, headers: { ...BASE_HEADERS, "Content-Type": "text/html; charset=utf-8",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' https://opencopack.com; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Frame-Options": "DENY", ...extra } });
}
function cors(env) {
  return { "Access-Control-Allow-Origin": env.SITE_ORIGIN, "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type", "Access-Control-Max-Age": "86400", Vary: "Origin" };
}

// Fixed-window rate limit. Keys are HMACed so no raw IPs or emails are stored.
async function limited(env, bucket, raw, limit, windowSec) {
  const k = bucket + ":" + (await hmac(env, bucket + "|" + raw)).slice(0, 22);
  const win = Math.floor(Date.now() / 1000 / windowSec) * windowSec;
  const row = await env.DB.prepare("INSERT INTO rl (k, win, n) VALUES (?1, ?2, 1) ON CONFLICT(k, win) DO UPDATE SET n = n + 1 RETURNING n")
    .bind(k, win).first();
  return (row?.n ?? 1) > limit;
}
const clientIp = (req) => req.headers.get("CF-Connecting-IP") || "0.0.0.0";

async function audit(env, actor, action, claimId, detail) {
  await env.DB.prepare("INSERT INTO audit (at, actor, action, claim_id, detail) VALUES (?1, ?2, ?3, ?4, ?5)")
    .bind(nowIso(), actor, action, claimId || null, detail ? String(detail).slice(0, 500) : null).run();
}

// ---------- plants + domains ----------
function hostOf(url) {
  try { return new URL(/^https?:\/\//i.test(url) ? url : "https://" + url).hostname.toLowerCase().replace(/^www\./, ""); } catch { return ""; }
}
async function plants(env, ctx) {
  // Cached per isolate for 10 minutes; the edge cache also holds successful responses for 10 minutes.
  const now = Date.now();
  if (!globalThis.__plants || now - globalThis.__plants.t > 600000) {
    let map = {};
    const res = await fetch(env.SITE_ORIGIN + "/plants.json", { cf: { cacheTtlByStatus: { "200-299": 600, "300-599": 0 } } });
    if (res.ok) {
      const data = await res.json().catch(() => ({}));
      map = data.plants || {};
    }
    globalThis.__plants = { t: Object.keys(map).length ? now : now - 540000, map, status: res.status };
  }
  const out = { ...globalThis.__plants.map };
  if (env.TEST_PLANTS) Object.assign(out, JSON.parse(env.TEST_PLANTS));
  // Optional private test listings, kept only in D1 (never on the public site). Slugs must start with "zz-test-".
  try {
    const rows = (await env.DB.prepare("SELECT slug, name, domains FROM test_plants WHERE slug LIKE 'zz-test-%'").all()).results || [];
    for (const r of rows) out[r.slug] = { name: r.name, state: "", domain: r.domains.split(",")[0], domains: r.domains.split(",") };
  } catch { /* table absent: no test listings */ }
  return out;
}
function domainMatch(emailDomain, siteDomain) {
  if (!emailDomain || !siteDomain) return false;
  const e = emailDomain.replace(/^www\./, ""), s = siteDomain.replace(/^www\./, "");
  return e === s || e.endsWith("." + s) || s.endsWith("." + e);
}

// ---------- mail ----------
// Team notifications only: Cloudflare send_email, which is free to verified destinations (opencopack@gmail.com).
async function sendMail(env, { to, subject, text, replyTo }) {
  const from = env.MAIL_FROM || "noreply@opencopack.com";
  try {
    await env.EMAIL.send({ from: { email: from, name: "OpenCopack" }, to, subject, text, replyTo: replyTo || "partners@opencopack.com" });
  } catch (e) {
    // Older runtimes: fall back to a raw MIME message.
    const msgId = "<" + randId(9) + "@opencopack.com>";
    const raw = ["From: OpenCopack <" + from + ">", "To: " + to, "Reply-To: " + (replyTo || "partners@opencopack.com"),
      "Subject: " + subject.replace(/[\r\n]/g, " "), "Message-ID: " + msgId, "Date: " + new Date().toUTCString(), "MIME-Version: 1.0",
      "Content-Type: text/plain; charset=utf-8", "Content-Transfer-Encoding: 8bit", "", text].join("\r\n");
    await env.EMAIL.send(new EmailMessage(from, to, raw));
  }
  return "cloudflare";
}
// Claimant confirmation links go through Resend's free plan (100/day); capped at RESEND_DAILY_CAP (default 20) per UTC day.
// Returns { ok: true } or { ok: false, reason } and never throws. Never logs the address or the key.
async function sendVerification(env, { to, name, plantName, changeType, link }) {
  if (!env.RESEND_API_KEY) return { ok: false, reason: "RESEND_API_KEY not set" };
  const cap = parseInt(env.RESEND_DAILY_CAP || "20", 10) || 20;
  if (await limited(env, "resend-day", "all", cap, DAY)) return { ok: false, reason: "daily send cap (" + cap + ") reached" };
  const action = changeType === "remove" ? "remove the listing for" : changeType === "add-details" ? "add details to the listing for" : "correct the listing for";
  const text = [
    "Hello " + name + ",", "",
    "Someone using this email address asked OpenCopack to " + action + " " + plantName + ".",
    "To confirm the request came from you, open this link within 24 hours and press Confirm:", "",
    link, "",
    "If you didn't request this, ignore it. Nothing will change.", "",
    "OpenCopack is a free directory of U.S. food and beverage co-packers. We don't charge for listings, corrections or removals.",
    "Questions: reply to this email or write to partners@opencopack.com.", "",
    "OpenCopack · https://opencopack.com",
  ].join("\n");
  const html = `<div style="font-family:Georgia,serif;font-size:16px;line-height:1.5;color:#1B1A17;max-width:560px">
<p>Hello ${esc(name)},</p>
<p>Someone using this email address asked OpenCopack to ${esc(action)} <strong>${esc(plantName)}</strong>.</p>
<p>To confirm the request came from you, open this link within 24 hours and press Confirm:</p>
<p><a href="${esc(link)}" style="display:inline-block;background:#1B1A17;color:#EDE4D3;padding:10px 16px;text-decoration:none">Confirm my request</a></p>
<p style="font-size:13px;word-break:break-all">${esc(link)}</p>
<p><strong>If you didn't request this, ignore it.</strong> Nothing will change.</p>
<p style="font-size:14px;color:#4D473D">OpenCopack is a free directory of U.S. food and beverage co-packers. We don't charge for listings, corrections or removals. Questions: reply to this email or write to <a href="mailto:partners@opencopack.com">partners@opencopack.com</a>.</p>
<p style="font-size:14px;color:#4D473D">OpenCopack · <a href="https://opencopack.com">opencopack.com</a></p></div>`;
  try {
    const r = await fetch("https://api.resend.com/emails", {
      method: "POST", signal: AbortSignal.timeout(10000),
      headers: { Authorization: "Bearer " + env.RESEND_API_KEY, "Content-Type": "application/json" },
      body: JSON.stringify({ from: "OpenCopack <noreply@opencopack.com>", to: [to], reply_to: "partners@opencopack.com",
        subject: "Confirm your OpenCopack listing request for " + plantName, text, html }),
    });
    if (!r.ok) return { ok: false, reason: "Resend HTTP " + r.status };
    return { ok: true };
  } catch (e) {
    return { ok: false, reason: "Resend request failed (" + String(e && e.name || "error").slice(0, 40) + ")" };
  }
}
async function notifyTeam(env, subject, lines) {
  try { await sendMail(env, { to: env.NOTIFY_TO, subject, text: lines.join("\n") }); return true; }
  catch (e) { console.log("notify failed", String(e && e.message || e).slice(0, 120)); return false; }
}
function claimSummary(env, c) {
  return [
    "Plant: " + (c.plant_name || c.plant_slug) + " (" + c.plant_slug + ")",
    "Listing: " + env.SITE_ORIGIN + "/plants/" + c.plant_slug + "/",
    "Request: " + (CHANGE_TYPES[c.change_type] || c.change_type),
    "Status: " + c.status + " | verification: " + c.verification + (c.verify_reason ? " (" + c.verify_reason + ")" : ""),
    "Name: " + c.name + (c.role ? ", " + c.role : ""),
    "Email: " + c.email + (c.phone ? " | Phone: " + c.phone : ""),
    "", "Details:", c.details || "(none)", "",
    "Admin: " + env.API_ORIGIN + "/admin/claim/" + c.id,
    "Submitted " + et(c.created_at),
  ];
}

// ---------- Turnstile ----------
async function turnstileOk(env, token, ip) {
  if (!env.TURNSTILE_SECRET) return { ok: true, skipped: true };
  if (typeof token !== "string" || !token || token.length > 2048) return { ok: false };
  try {
    const r = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", {
      method: "POST", signal: AbortSignal.timeout(10000),
      body: new URLSearchParams({ secret: env.TURNSTILE_SECRET, response: token, remoteip: ip }),
    });
    if (!r.ok) return { ok: false };
    const d = await r.json();
    const hosts = (env.TURNSTILE_HOSTNAMES || "opencopack.com").split(",").map((s) => s.trim());
    return { ok: !!d.success && d.action === "claim" && hosts.includes(d.hostname) };
  } catch { return { ok: false }; }
}

// ---------- public claim flow ----------
async function handleClaim(req, env, ctx) {
  const h = cors(env);
  const ip = clientIp(req);
  if (await limited(env, "claim-ip", ip, 6, 3600)) return json({ ok: false, error: "Too many requests from your network. Please try again in an hour, or email partners@opencopack.com." }, 429, h);
  let f;
  const ct = req.headers.get("Content-Type") || "";
  try {
    if (ct.includes("application/json")) f = await req.json();
    else f = Object.fromEntries(await req.formData());
  } catch { return json({ ok: false, error: "Could not read the form." }, 400, h); }
  if (clip(f.website_url, 10)) return json({ ok: true, status: "received", message: "Thanks. We received your request." }, 200, h); // honeypot

  const ts = await turnstileOk(env, f["cf-turnstile-response"], ip);
  if (!ts.ok) return json({ ok: false, error: "The spam check did not pass. Reload the page and try again." }, 403, h);

  const plant_slug = clip(f.plant, 120).toLowerCase();
  const name = clip(f.name, 120), role = clip(f.role, 120), phone = clip(f.phone, 40), details = clip(f.details, 4000);
  const email = clip(f.email, 254).toLowerCase();
  const change_type = clip(f.change_type, 20);
  const errs = [];
  if (!/^[a-z0-9][a-z0-9-]{0,119}$/.test(plant_slug)) errs.push("Choose the listing you are asking about.");
  if (!name) errs.push("Enter your name.");
  if (!/^[^\s@<>()",;]+@[a-z0-9.-]+\.[a-z]{2,}$/.test(email)) errs.push("Enter a valid business email address.");
  if (!CHANGE_TYPES[change_type]) errs.push("Choose what you want to change.");
  if (change_type !== "remove" && !details) errs.push("Tell us what should change.");
  if (errs.length) return json({ ok: false, error: errs.join(" ") }, 400, h);
  if (await limited(env, "claim-email", email, 3, DAY)) return json({ ok: false, error: "We already have several requests from this address today. We will reply by email." }, 429, h);

  let plantMap;
  try { plantMap = await plants(env, ctx); } catch { plantMap = {}; }
  const plant = plantMap[plant_slug];
  const emailDomain = email.split("@")[1];
  const domains = plant ? (plant.domains && plant.domains.length ? plant.domains : (plant.domain ? [plant.domain] : [])) : [];
  const matched = domains.find((d) => domainMatch(emailDomain, d));
  const siteDomain = matched || domains[0] || "";
  let status = "manual-review", verification = "manual", reason = "";
  if (!plant) reason = "listing not found";
  else if (FREE_MAIL.has(emailDomain) && !(env.TEST_PLANTS && plant_slug.startsWith("zz-test-") && plant.test_allow_freemail)) reason = "free email provider";
  else if (!domains.length) reason = "listing has no website or company email domain";
  else if (!matched) reason = "email domain does not match listing website";
  else { status = "new"; verification = "pending-email"; reason = "domain match"; }

  const id = "c_" + randId(9);
  const t = nowIso();
  const c = { id, created_at: t, updated_at: t, plant_slug, plant_name: plant ? plant.name : null, name, role, email, phone, change_type, details,
    status, verification, verify_reason: reason, email_domain: emailDomain, site_domain: siteDomain || null, verify_nonce: null, verify_expires: null };

  let link = null;
  if (verification === "pending-email") {
    c.verify_nonce = randId(12);
    const exp = Math.floor(Date.now() / 1000) + DAY;
    c.verify_expires = new Date(exp * 1000).toISOString();
    const payload = b64uStr(JSON.stringify({ c: id, n: c.verify_nonce, e: exp }));
    link = env.API_ORIGIN + "/v/" + payload + "." + (await hmac(env, "verify|" + payload));
  }
  await env.DB.prepare(`INSERT INTO claims (id, created_at, updated_at, plant_slug, plant_name, name, role, email, phone, change_type, details,
      status, verification, verify_reason, email_domain, site_domain, verify_nonce, verify_expires) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14,?15,?16,?17,?18)`)
    .bind(id, t, t, plant_slug, c.plant_name, name, role || null, email, phone || null, change_type, details || null, status, verification, reason,
      emailDomain, c.site_domain, c.verify_nonce, c.verify_expires).run();
  await audit(env, "public", "claim.submitted", id, "status=" + status + "; " + reason);

  let message;
  if (link) {
    const sent = await sendVerification(env, { to: email, name, plantName: plant.name, changeType: change_type, link });
    if (sent.ok) {
      await audit(env, "system", "verify.email_sent", id, "via Resend");
      message = "Check your inbox at " + email + ". We sent a confirmation link that works for 24 hours. Once you click it, we will " +
        (change_type === "remove" ? "remove the listing, usually within one business day." : "review and apply your changes, usually within two business days.") +
        " If it doesn't arrive in a few minutes, check spam or email partners@opencopack.com.";
    } else {
      await env.DB.prepare("UPDATE claims SET status='manual-review', verification='email-failed', verify_reason=?2, verify_nonce=NULL, updated_at=?3 WHERE id=?1")
        .bind(id, "domain match; confirmation email not sent", nowIso()).run();
      await audit(env, "system", "verify.email_failed", id, sent.reason);
      c.status = "manual-review"; c.verification = "email-failed"; c.verify_reason = "domain match; confirmation email not sent (" + sent.reason + ")";
      message = "Thanks, we received your request. Your email domain matches the listing, but we couldn't send the confirmation email automatically right now, so a person will confirm it and reply from partners@opencopack.com, usually within two business days.";
    }
  } else {
    message = "Thanks, we received your request. " + (reason === "free email provider"
      ? "Because it came from a personal email provider, a person will check it against the listing before anything changes."
      : reason === "email domain does not match listing website" ? "Because your email domain doesn't match the website on the listing, a person will check it before anything changes."
      : "A person will review it before anything changes.") + " We usually reply from partners@opencopack.com within two business days, and we may ask you to confirm from a company address or by phone.";
  }
  ctx.waitUntil((async () => {
    const ok = await notifyTeam(env, "[OpenCopack claim] " + (CHANGE_TYPES[c.change_type]) + " · " + (c.plant_name || c.plant_slug) + " · " + c.status, claimSummary(env, c));
    if (!ok) await audit(env, "system", "notify.failed", id, null);
  })());
  return json({ ok: true, id, status: c.status, verification: c.verification, message }, 200, h);
}

async function parseVerify(env, token) {
  const [payload, sig] = String(token || "").split(".");
  if (!payload || !sig || !safeEq(sig, await hmac(env, "verify|" + payload))) return null;
  try { const d = JSON.parse(unb64uStr(payload)); return d; } catch { return null; }
}
function page(title, body) {
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>${esc(title)} — OpenCopack</title><style>${CSS}</style></head>
<body><header class="top"><a href="https://opencopack.com/" class="brand">OpenCopack</a></header><main class="wrap">${body}</main></body></html>`;
}
async function handleVerify(req, env, token) {
  const ip = clientIp(req);
  if (await limited(env, "verify-ip", ip, 30, 3600)) return html(page("Slow down", "<h1>Too many attempts</h1><p>Try again in an hour.</p>"), 429);
  const d = await parseVerify(env, token);
  const bad = (msg) => html(page("Link not valid", `<h1>This link can't be used</h1><p>${msg}</p><p>Submit the <a href="https://opencopack.com/claim/">claim form</a> again, or email <a href="mailto:partners@opencopack.com">partners@opencopack.com</a>.</p>`), 400);
  if (!d) return bad("The link is incomplete or was changed.");
  if (Date.now() / 1000 > d.e) return bad("It expired after 24 hours.");
  const c = await env.DB.prepare("SELECT * FROM claims WHERE id=?1").bind(d.c).first();
  if (!c) return bad("We couldn't find that request.");
  if (c.verification === "email-verified") return html(page("Already confirmed", `<h1>Already confirmed</h1><p>Your request for ${esc(c.plant_name)} is confirmed. We'll email you when it's done.</p>`));
  if (!c.verify_nonce || !safeEq(c.verify_nonce, d.n)) return bad("It was already used or replaced.");
  if (req.method === "GET") {
    // Confirm with a button so mail scanners that prefetch links don't confirm by accident.
    return html(page("Confirm request", `<h1>Confirm your request</h1><p>${esc(CHANGE_TYPES[c.change_type])} for <strong>${esc(c.plant_name)}</strong>, submitted by ${esc(c.email)}.</p>
<form method="post"><button class="btn" type="submit">Confirm</button></form>`));
  }
  const t = nowIso();
  const r = await env.DB.prepare("UPDATE claims SET status='verified', verification='email-verified', verified_at=?2, verify_nonce=NULL, updated_at=?2 WHERE id=?1 AND verify_nonce=?3")
    .bind(c.id, t, d.n).run();
  if (!r.meta.changes) return bad("It was already used.");
  await audit(env, "public", "claim.email_verified", c.id, null);
  const c2 = { ...c, status: "verified", verification: "email-verified" };
  await notifyTeam(env, "[OpenCopack claim] VERIFIED " + (c.change_type === "remove" ? "REMOVAL" : CHANGE_TYPES[c.change_type]) + " · " + c.plant_name, claimSummary(env, c2));
  const next = c.change_type === "remove" ? "We'll take the listing down, usually within one business day, and email you when it's gone."
    : "We'll review your changes against what you sent and update the listing, usually within two business days. We'll email you when it's live.";
  return html(page("Confirmed", `<h1>Thanks, you're confirmed</h1><p>${next}</p><p><a href="https://opencopack.com/plants/${esc(c.plant_slug)}/">Back to the listing</a></p>`));
}

// ---------- auth ----------
async function agentFromBearer(req, env) {
  const m = (req.headers.get("Authorization") || "").match(/^Bearer\s+(\S{20,200})$/);
  if (!m) return null;
  const hsh = await sha256hex(m[1]);
  let map = {};
  try { map = JSON.parse(env.AGENT_TOKENS || "{}"); } catch {}
  let who = null;
  for (const [name, h] of Object.entries(map)) if (safeEq(h, hsh)) who = name;
  return who && ROLES.includes(who) ? who : null;
}
const COOKIE = "__Host-oc_admin";
async function makeSession(env) {
  const p = b64uStr(JSON.stringify({ s: "admin", e: Math.floor(Date.now() / 1000) + 8 * 3600, x: randId(16) }));
  return p + "." + (await hmac(env, "sess|" + p));
}
async function readSession(req, env) {
  const m = (req.headers.get("Cookie") || "").match(new RegExp(COOKIE + "=([^;]+)"));
  if (!m) return null;
  const [p, sig] = m[1].split(".");
  if (!p || !sig || !safeEq(sig, await hmac(env, "sess|" + p))) return null;
  try { const d = JSON.parse(unb64uStr(p)); return d.e > Date.now() / 1000 ? d : null; } catch { return null; }
}
function sameOrigin(req, env) {
  const o = req.headers.get("Origin");
  if (o) return o === env.API_ORIGIN || o === new URL(req.url).origin;
  const r = req.headers.get("Referer");
  return !r || r.startsWith(env.API_ORIGIN) || r.startsWith(new URL(req.url).origin);
}

// Permission model: admin (Melanie) and mogul can do everything. Other roles can note, assign, and set manual-review.
function can(actor, op, target) {
  if (actor === "admin" || actor === "mogul") {
    if (op === "status") return STATUSES.includes(target) && target !== "new";
    return true;
  }
  if (op === "note" || op === "assign") return true;
  if (op === "status") return target === "manual-review";
  return false;
}
const actorLabel = (a) => (a === "admin" ? "admin (Melanie)" : a);

// ---------- shared mutations ----------
async function getClaim(env, id) {
  if (!/^c_[A-Za-z0-9_-]{6,20}$/.test(id || "")) return null;
  return env.DB.prepare("SELECT * FROM claims WHERE id=?1").bind(id).first();
}
function publicClaim(c) {
  if (!c) return c;
  const { verify_nonce, ...rest } = c;
  return rest;
}
async function doStatus(env, actor, c, status, note) {
  if (!STATUSES.includes(status)) return { code: 400, error: "unknown status; use one of " + STATUSES.join(", ") };
  if (!can(actor, "status", status)) return { code: 403, error: actor + " may not set status '" + status + "'" + (actor !== "mogul" ? " (only mogul or admin can approve, reject, apply or remove)" : "") };
  if (status === "removed" && c.change_type !== "remove") return { code: 409, error: "'removed' is only for removal requests" };
  await env.DB.prepare("UPDATE claims SET status=?2, updated_at=?3 WHERE id=?1").bind(c.id, status, nowIso()).run();
  await audit(env, actorLabel(actor), "claim.status", c.id, c.status + " -> " + status);
  if (note) await doNote(env, actor, c, note);
  return { ok: true };
}
async function doAssign(env, actor, c, to) {
  to = String(to || "").toLowerCase();
  if (to && !ROLES.includes(to)) return { code: 400, error: "assign to one of " + ROLES.join(", ") + " (or empty to unassign)" };
  if (!can(actor, "assign")) return { code: 403, error: "not allowed" };
  await env.DB.prepare("UPDATE claims SET assigned_to=?2, updated_at=?3 WHERE id=?1").bind(c.id, to || null, nowIso()).run();
  await audit(env, actorLabel(actor), "claim.assign", c.id, (c.assigned_to || "-") + " -> " + (to || "-"));
  return { ok: true };
}
async function doNote(env, actor, c, body) {
  body = clip(body, 4000);
  if (!body) return { code: 400, error: "note body is empty" };
  if (!can(actor, "note")) return { code: 403, error: "not allowed" };
  await env.DB.prepare("INSERT INTO notes (claim_id, at, actor, body) VALUES (?1, ?2, ?3, ?4)").bind(c.id, nowIso(), actorLabel(actor), body).run();
  await env.DB.prepare("UPDATE claims SET updated_at=?2 WHERE id=?1").bind(c.id, nowIso()).run();
  await audit(env, actorLabel(actor), "claim.note", c.id, "note added (" + body.length + " chars)");
  return { ok: true };
}
async function listClaims(env, q) {
  const where = [], args = [];
  if (q.status && STATUSES.includes(q.status)) { where.push("status=?" + (args.length + 1)); args.push(q.status); }
  if (q.plant) { where.push("plant_slug=?" + (args.length + 1)); args.push(String(q.plant).toLowerCase().slice(0, 120)); }
  if (q.assigned) { where.push("assigned_to=?" + (args.length + 1)); args.push(String(q.assigned).toLowerCase()); }
  const limit = Math.min(Math.max(parseInt(q.limit || "100", 10) || 100, 1), 500);
  const sql = "SELECT id, created_at, updated_at, plant_slug, plant_name, change_type, status, verification, verify_reason, assigned_to, email_domain, site_domain FROM claims" +
    (where.length ? " WHERE " + where.join(" AND ") : "") + " ORDER BY created_at DESC LIMIT " + limit;
  return (await env.DB.prepare(sql).bind(...args).all()).results;
}

// ---------- JSON API ----------
async function handleApi(req, env, url) {
  const ip = clientIp(req);
  const actor = await agentFromBearer(req, env);
  if (!actor) {
    if (await limited(env, "api-fail", ip, 20, 900)) return json({ ok: false, error: "rate limited" }, 429);
    return json({ ok: false, error: "missing or invalid bearer token" }, 401, { "WWW-Authenticate": "Bearer" });
  }
  if (await limited(env, "api-" + actor, actor, 240, 60)) return json({ ok: false, error: "rate limited" }, 429);
  const parts = url.pathname.replace(/\/+$/, "").split("/").slice(2); // after /api
  const q = Object.fromEntries(url.searchParams);
  const body = req.method === "POST" ? await req.json().catch(() => ({})) : {};
  if (parts[0] === "me" && req.method === "GET")
    return json({ ok: true, actor, can: { note: true, assign: true, statuses: STATUSES.filter((s) => can(actor, "status", s)) } });
  if (parts[0] === "audit" && req.method === "GET") {
    const lim = Math.min(parseInt(q.limit || "100", 10) || 100, 1000);
    const rows = q.claim
      ? (await env.DB.prepare("SELECT * FROM audit WHERE claim_id=?1 ORDER BY id DESC LIMIT " + lim).bind(q.claim).all()).results
      : (await env.DB.prepare("SELECT * FROM audit ORDER BY id DESC LIMIT " + lim).all()).results;
    return json({ ok: true, audit: rows.map((r) => ({ ...r, at_et: et(r.at) })) });
  }
  if (parts[0] !== "claims") return json({ ok: false, error: "not found" }, 404);
  if (parts.length === 1 && req.method === "GET") return json({ ok: true, claims: (await listClaims(env, q)).map((c) => ({ ...c, created_et: et(c.created_at) })) });
  const c = await getClaim(env, parts[1]);
  if (!c) return json({ ok: false, error: "claim not found" }, 404);
  if (parts.length === 2 && req.method === "GET") {
    const notes = (await env.DB.prepare("SELECT at, actor, body FROM notes WHERE claim_id=?1 ORDER BY id").bind(c.id).all()).results;
    const log = (await env.DB.prepare("SELECT at, actor, action, detail FROM audit WHERE claim_id=?1 ORDER BY id").bind(c.id).all()).results;
    await audit(env, actorLabel(actor), "claim.view", c.id, null);
    return json({ ok: true, claim: { ...publicClaim(c), created_et: et(c.created_at) }, notes: notes.map((n) => ({ ...n, at_et: et(n.at) })), audit: log.map((a) => ({ ...a, at_et: et(a.at) })) });
  }
  if (req.method !== "POST") return json({ ok: false, error: "method not allowed" }, 405);
  let r;
  if (parts[2] === "status") r = await doStatus(env, actor, c, String(body.status || ""), body.note);
  else if (parts[2] === "assign") r = await doAssign(env, actor, c, body.to);
  else if (parts[2] === "notes") r = await doNote(env, actor, c, body.body);
  else return json({ ok: false, error: "not found" }, 404);
  if (!r.ok) {
    if (r.code === 403) await audit(env, actorLabel(actor), "denied." + parts[2], c.id, r.error);
    return json({ ok: false, error: r.error }, r.code);
  }
  return json({ ok: true, claim: publicClaim(await getClaim(env, c.id)) });
}

// ---------- admin UI ----------
const CSS = `:root{--ink:#1B1A17;--kraft:#E2D6BF;--paper:#EDE4D3;--red:#A4321C;--line:#1B1A17}
*{box-sizing:border-box;border-radius:0}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.5 Georgia,'Newsreader',serif}
.top{background:var(--ink);padding:12px 20px}.brand{color:var(--paper);font-weight:700;text-decoration:none;font-family:'IBM Plex Mono',monospace}
.top nav{display:inline;margin-left:20px}.top nav a{color:var(--kraft);margin-right:14px;font-family:'IBM Plex Mono',monospace;font-size:14px}
.wrap{max-width:1100px;margin:0 auto;padding:24px 20px}h1{font-size:28px;margin:0 0 12px}h2{font-size:20px;margin:28px 0 8px}
table{border-collapse:collapse;width:100%;background:#fff}th,td{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top;font-size:14px}
th{background:var(--kraft)}.mono,code{font-family:'IBM Plex Mono',monospace;font-size:13px}
input,select,textarea,button{font:inherit;border:1px solid var(--ink);background:#fff;padding:6px 8px}textarea{width:100%;min-height:90px}
.btn,button{background:var(--ink);color:var(--paper);cursor:pointer;border:1px solid var(--ink);padding:8px 14px;text-decoration:none;display:inline-block}
.btn.alt{background:var(--paper);color:var(--ink)}.row{display:flex;gap:10px;flex-wrap:wrap;align-items:end;margin:10px 0}
.tag{display:inline-block;border:1px solid var(--ink);padding:0 6px;font-family:'IBM Plex Mono',monospace;font-size:12px}
.tag.verified{background:#DDE8C8}.tag.manual-review{background:#F3D9A4}.tag.removed,.tag.rejected{background:#E8C4B8}.tag.applied,.tag.approved{background:#C8D8E8}
dl{display:grid;grid-template-columns:180px 1fr;gap:4px 12px;background:#fff;border:1px solid var(--ink);padding:12px}dt{font-weight:700}dd{margin:0;white-space:pre-wrap}
.flash{border:1px solid var(--ink);background:#fff;padding:8px 12px;margin:10px 0}.err{border-color:var(--red);color:var(--red)}
.box{border:1px solid var(--ink);background:#fff;padding:12px;margin:10px 0}`;
function adminPage(title, body, sess) {
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>${esc(title)} — OpenCopack admin</title><style>${CSS}</style></head><body>
<header class="top"><a class="brand" href="/admin">OpenCopack · claims admin</a>${sess ? `<nav><a href="/admin">Queue</a><a href="/admin/audit">Audit log</a></nav>
<form method="post" action="/admin/logout" style="display:inline;float:right"><input type="hidden" name="csrf" value="${esc(sess.x)}"><button class="btn alt" style="padding:2px 8px">Sign out</button></form>` : ""}</header>
<main class="wrap">${body}</main></body></html>`;
}
const tag = (s) => `<span class="tag ${esc(s)}">${esc(s)}</span>`;

async function handleAdmin(req, env, url) {
  const ip = clientIp(req);
  const path = url.pathname.replace(/\/+$/, "") || "/admin";
  const sess = await readSession(req, env);
  if (path === "/admin/login" && req.method === "POST") {
    if (!sameOrigin(req, env)) return html(adminPage("Forbidden", "<h1>Forbidden</h1>"), 403);
    if (await limited(env, "login", ip, 8, 900)) return html(adminPage("Slow down", "<h1>Too many sign-in attempts</h1><p>Wait 15 minutes.</p>"), 429);
    const f = await req.formData();
    const tok = String(f.get("token") || "");
    const ok = tok.length >= 20 && env.ADMIN_TOKEN_HASH && safeEq(await sha256hex(tok), env.ADMIN_TOKEN_HASH);
    if (!ok) { await audit(env, "unknown", "admin.login_failed", null, null); return html(adminPage("Sign in", loginForm("That token didn't match.")), 401); }
    await audit(env, "admin (Melanie)", "admin.login", null, null);
    return new Response(null, { status: 303, headers: { ...BASE_HEADERS, Location: "/admin",
      "Set-Cookie": `${COOKIE}=${await makeSession(env)}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=28800` } });
  }
  if (!sess) return html(adminPage("Sign in", loginForm()), path === "/admin" ? 200 : 401);
  if (await limited(env, "admin-ui", ip, 300, 60)) return html(adminPage("Slow down", "<h1>Rate limited</h1>"), 429);

  if (req.method === "POST") {
    if (!sameOrigin(req, env)) return html(adminPage("Forbidden", "<h1>Forbidden (origin)</h1>", sess), 403);
    const f = await req.formData();
    if (!safeEq(String(f.get("csrf") || ""), sess.x)) return html(adminPage("Forbidden", "<h1>Forbidden (CSRF)</h1><p>Reload the page and try again.</p>", sess), 403);
    if (path === "/admin/logout") {
      await audit(env, "admin (Melanie)", "admin.logout", null, null);
      return new Response(null, { status: 303, headers: { ...BASE_HEADERS, Location: "/admin", "Set-Cookie": `${COOKIE}=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0` } });
    }
    const m = path.match(/^\/admin\/claim\/([^/]+)\/action$/);
    if (m) {
      const c = await getClaim(env, m[1]);
      if (!c) return html(adminPage("Not found", "<h1>Not found</h1>", sess), 404);
      const op = String(f.get("op") || "");
      let r;
      if (op === "status") r = await doStatus(env, "admin", c, String(f.get("status") || ""), f.get("note"));
      else if (op === "assign") r = await doAssign(env, "admin", c, f.get("to"));
      else if (op === "note") r = await doNote(env, "admin", c, f.get("body"));
      else r = { code: 400, error: "unknown action" };
      const q = r.ok ? "ok=1" : "err=" + encodeURIComponent(r.error);
      return new Response(null, { status: 303, headers: { ...BASE_HEADERS, Location: "/admin/claim/" + c.id + "?" + q } });
    }
    return html(adminPage("Not found", "<h1>Not found</h1>", sess), 404);
  }

  if (path === "/admin") {
    const q = Object.fromEntries(url.searchParams);
    const rows = await listClaims(env, q);
    const counts = (await env.DB.prepare("SELECT status, COUNT(*) n FROM claims GROUP BY status").all()).results;
    const cnt = Object.fromEntries(counts.map((r) => [r.status, r.n]));
    const opt = (v, cur, label) => `<option value="${esc(v)}"${v === (cur || "") ? " selected" : ""}>${esc(label || v || "any")}</option>`;
    const body = `<h1>Claim queue</h1>
<p class="mono">${STATUSES.map((s) => `<a href="/admin?status=${s}">${s}</a>: ${cnt[s] || 0}`).join(" · ")}</p>
<form class="row" method="get" action="/admin">
<label>Status<br><select name="status">${opt("", q.status, "any")}${STATUSES.map((s) => opt(s, q.status)).join("")}</select></label>
<label>Plant slug<br><input name="plant" value="${esc(q.plant || "")}" size="28"></label>
<label>Assigned<br><select name="assigned">${opt("", q.assigned, "anyone")}${ROLES.map((s) => opt(s, q.assigned)).join("")}</select></label>
<button type="submit">Filter</button> <a class="btn alt" href="/admin">Clear</a></form>
<table><thead><tr><th>Submitted (ET)</th><th>Plant</th><th>Request</th><th>Status</th><th>Verification</th><th>Assigned</th><th></th></tr></thead><tbody>
${rows.map((c) => `<tr><td class="mono">${esc(et(c.created_at))}</td><td>${esc(c.plant_name || c.plant_slug)}<br><span class="mono">${esc(c.plant_slug)}</span></td>
<td>${esc(CHANGE_TYPES[c.change_type] || c.change_type)}</td><td>${tag(c.status)}</td><td class="mono">${esc(c.verification)}<br>${esc(c.verify_reason || "")}</td>
<td>${esc(c.assigned_to || "—")}</td><td><a href="/admin/claim/${esc(c.id)}">Open</a></td></tr>`).join("") || `<tr><td colspan="7">No claims match.</td></tr>`}
</tbody></table>`;
    return html(adminPage("Queue", body, sess));
  }
  const dm = path.match(/^\/admin\/claim\/([^/]+)$/);
  if (dm) {
    const c = await getClaim(env, dm[1]);
    if (!c) return html(adminPage("Not found", "<h1>Not found</h1>", sess), 404);
    const notes = (await env.DB.prepare("SELECT at, actor, body FROM notes WHERE claim_id=?1 ORDER BY id").bind(c.id).all()).results;
    const log = (await env.DB.prepare("SELECT at, actor, action, detail FROM audit WHERE claim_id=?1 ORDER BY id").bind(c.id).all()).results;
    const flash = url.searchParams.get("ok") ? `<p class="flash">Saved.</p>` : url.searchParams.get("err") ? `<p class="flash err">${esc(url.searchParams.get("err"))}</p>` : "";
    const csrf = `<input type="hidden" name="csrf" value="${esc(sess.x)}">`;
    const body = `<p><a href="/admin">← Queue</a></p>${flash}<h1>${esc(c.plant_name || c.plant_slug)} ${tag(c.status)}</h1>
<dl><dt>Claim ID</dt><dd class="mono">${esc(c.id)}</dd><dt>Listing</dt><dd><a href="${esc(env.SITE_ORIGIN)}/plants/${esc(c.plant_slug)}/">${esc(env.SITE_ORIGIN)}/plants/${esc(c.plant_slug)}/</a></dd>
<dt>Request</dt><dd>${esc(CHANGE_TYPES[c.change_type] || c.change_type)}</dd><dt>Name / role</dt><dd>${esc(c.name)}${c.role ? ", " + esc(c.role) : ""}</dd>
<dt>Email</dt><dd class="mono">${esc(c.email)}</dd><dt>Phone</dt><dd class="mono">${esc(c.phone || "—")}</dd>
<dt>Details</dt><dd>${esc(c.details || "—")}</dd>
<dt>Verification</dt><dd class="mono">${esc(c.verification)} — ${esc(c.verify_reason || "")}\nemail domain: ${esc(c.email_domain || "")} · listing domain: ${esc(c.site_domain || "—")}${c.verified_at ? "\nverified " + esc(et(c.verified_at)) : ""}</dd>
<dt>Assigned to</dt><dd>${esc(c.assigned_to || "—")}</dd><dt>Submitted</dt><dd class="mono">${esc(et(c.created_at))} · updated ${esc(et(c.updated_at))}</dd></dl>
<div class="row">
<form class="box" method="post" action="/admin/claim/${esc(c.id)}/action">${csrf}<input type="hidden" name="op" value="status">
<label>Set status<br><select name="status">${STATUSES.filter((s) => s !== "new").map((s) => `<option${s === c.status ? " selected" : ""}>${s}</option>`).join("")}</select></label>
<label><br><input name="note" placeholder="optional note" size="30"></label> <button>Update</button></form>
<form class="box" method="post" action="/admin/claim/${esc(c.id)}/action">${csrf}<input type="hidden" name="op" value="assign">
<label>Assign to<br><select name="to"><option value="">— unassigned —</option>${ROLES.map((r) => `<option${r === c.assigned_to ? " selected" : ""}>${r}</option>`).join("")}</select></label> <button>Assign</button></form>
</div>
<h2>Internal notes</h2>${notes.map((n) => `<div class="box"><span class="mono">${esc(et(n.at))} · ${esc(n.actor)}</span><br>${esc(n.body)}</div>`).join("") || "<p>No notes yet.</p>"}
<form method="post" action="/admin/claim/${esc(c.id)}/action">${csrf}<input type="hidden" name="op" value="note"><textarea name="body" required maxlength="4000" placeholder="Add an internal note"></textarea><p><button>Add note</button></p></form>
<h2>History</h2><table><thead><tr><th>When (ET)</th><th>Who</th><th>Action</th><th>Detail</th></tr></thead><tbody>
${log.map((a) => `<tr><td class="mono">${esc(et(a.at))}</td><td>${esc(a.actor)}</td><td class="mono">${esc(a.action)}</td><td>${esc(a.detail || "")}</td></tr>`).join("")}</tbody></table>`;
    return html(adminPage(c.plant_name || "Claim", body, sess));
  }
  if (path === "/admin/audit") {
    const rows = (await env.DB.prepare("SELECT * FROM audit ORDER BY id DESC LIMIT 500").all()).results;
    const body = `<h1>Audit log</h1><p>Append-only. Latest 500 entries. Times are Eastern.</p><table><thead><tr><th>#</th><th>When (ET)</th><th>Who</th><th>Action</th><th>Claim</th><th>Detail</th></tr></thead><tbody>
${rows.map((a) => `<tr><td class="mono">${a.id}</td><td class="mono">${esc(et(a.at))}</td><td>${esc(a.actor)}</td><td class="mono">${esc(a.action)}</td><td>${a.claim_id ? `<a class="mono" href="/admin/claim/${esc(a.claim_id)}">${esc(a.claim_id)}</a>` : ""}</td><td>${esc(a.detail || "")}</td></tr>`).join("")}</tbody></table>`;
    return html(adminPage("Audit log", body, sess));
  }
  return html(adminPage("Not found", "<h1>Not found</h1>", sess), 404);
}
function loginForm(err) {
  return `<h1>Sign in</h1>${err ? `<p class="flash err">${esc(err)}</p>` : ""}<p>Paste the OpenCopack admin token.</p>
<form method="post" action="/admin/login"><p><input type="password" name="token" autocomplete="current-password" size="50" required></p><p><button>Sign in</button></p></form>`;
}

// ---------- entry ----------
export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    const p = url.pathname;
    try {
      if (p === "/robots.txt") return new Response("User-agent: *\nDisallow: /\n", { headers: { ...BASE_HEADERS, "Content-Type": "text/plain" } });
      if (p === "/health" || p === "/") {
        let n = 0; try { n = Object.keys(await plants(env, ctx)).length; } catch {}
        return json({ ok: true, service: "opencopack-claims", turnstile: !!env.TURNSTILE_SECRET, confirm_email: env.RESEND_API_KEY ? "resend" : "off (manual review)", listings: n, listings_status: globalThis.__plants?.status });
      }
      if (p === "/claim") {
        if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: cors(env) });
        if (req.method === "POST") return await handleClaim(req, env, ctx);
        return json({ ok: false, error: "POST only" }, 405, cors(env));
      }
      const vm = p.match(/^\/v\/([A-Za-z0-9_.-]{20,600})$/);
      if (vm && (req.method === "GET" || req.method === "POST")) return await handleVerify(req, env, vm[1]);
      if (p === "/api" || p.startsWith("/api/")) return await handleApi(req, env, url);
      if (p === "/admin" || p.startsWith("/admin/")) return await handleAdmin(req, env, url);
      return json({ ok: false, error: "not found" }, 404);
    } catch (e) {
      console.log("error", p, String(e && e.message || e).slice(0, 200));
      return json({ ok: false, error: "Something went wrong on our side. Please email partners@opencopack.com." }, 500, p === "/claim" ? cors(env) : {});
    }
  },
  // Daily retention job: delete claims (and their notes) older than ~12 months, and old rate-limit rows.
  async scheduled(event, env) {
    const cutoff = new Date(Date.now() - 365 * DAY * 1000).toISOString();
    const old = (await env.DB.prepare("SELECT id FROM claims WHERE created_at < ?1").bind(cutoff).all()).results.map((r) => r.id);
    for (const id of old) {
      await env.DB.batch([env.DB.prepare("DELETE FROM notes WHERE claim_id=?1").bind(id), env.DB.prepare("DELETE FROM claims WHERE id=?1").bind(id)]);
    }
    if (old.length) await audit(env, "system", "retention.purge", null, old.length + " claims older than 12 months deleted");
    await env.DB.prepare("DELETE FROM rl WHERE win < ?1").bind(Math.floor(Date.now() / 1000) - 2 * DAY).run();
    // Expire stale confirmation links: move to manual review so a person follows up.
    const exp = await env.DB.prepare("UPDATE claims SET status='manual-review', verification='link-expired', verify_nonce=NULL, updated_at=?1 WHERE verification='pending-email' AND verify_expires < ?1 RETURNING id").bind(nowIso()).all();
    for (const r of exp.results || []) await audit(env, "system", "verify.expired", r.id, "confirmation link expired; moved to manual review");
  },
};
