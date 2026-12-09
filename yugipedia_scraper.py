#!/usr/bin/env python3
"""
Scraper kartu Rush Duel dari Yugipedia (via MediaWiki API resmi Yugipedia).
Sumber daftar:
  https://yugipedia.com/wiki/List_of_Rush_Duel_cards_by_Konami_index_number

Output mengikuti format DATA_YUGIPEDIA.ods:
  Card Number | Card Name | Type | Sub-Type 1..5 | ATK | DEF | EFFECT

Instalasi:
    pip install requests beautifulsoup4 pandas odfpy openpyxl curl_cffi
    (curl_cffi opsional tapi disarankan jika Yugipedia memberi 403)

Contoh:
    # semua kartu di halaman daftar tsb, hanya printing set RD/CA01
    python yugipedia_scraper.py --set RD/CA01 -o DATA_YUGIPEDIA.ods

    # semua printing, semua kartu di daftar (lama!)
    python yugipedia_scraper.py -o semua.xlsx

    # filter Konami ID, atau tes cepat 20 kartu
    python yugipedia_scraper.py --id-min 15150 --id-max 15200
    python yugipedia_scraper.py --limit 20

    # halaman daftar lain (lihat navigasi di halaman tsb)
    python yugipedia_scraper.py --list "List of Rush Duel cards by Konami index number/15000s"
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

import pandas as pd
import requests
from bs4 import BeautifulSoup

API = "https://yugipedia.com/api.php"
DEFAULT_LIST = "List of Rush Duel cards by Konami index number"
DELAY = 1.0
BATCH = 50            # batas judul per request MediaWiki
MAX_SUBTYPES = 5
BR_JOIN = ""          # file contoh menyambung baris tanpa spasi
CARDNO_RE = re.compile(r"\b[A-Z]{2}/[A-Z0-9]{2,6}-[A-Z]{2}\d{3,4}\b")

COLUMNS = (["Card Number", "Card Name", "Type"]
           + [f"Sub-Type {i}" for i in range(1, MAX_SUBTYPES + 1)]
           + ["ATK", "DEF", "EFFECT"])

# Isi YUGIPEDIA_CONTACT (email atau URL repo) agar admin wiki bisa menghubungi Anda;
# disarankan oleh kebijakan API MediaWiki, tetapi tidak wajib.
_CONTACT = os.environ.get("YUGIPEDIA_CONTACT", "").strip()
BOT_UA = "RushDuelDataScraper/1.0" + (f" ({_CONTACT})" if _CONTACT else "")
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")


class Fetcher:
    """Coba beberapa cara sampai ada yang tidak diblokir (403), lalu pakai terus."""

    def __init__(self):
        self.mode = None
        self.sessions = []
        s1 = requests.Session(); s1.headers["User-Agent"] = BOT_UA
        s2 = requests.Session(); s2.headers.update({
            "User-Agent": BROWSER_UA, "Accept": "application/json,text/html,*/*",
            "Accept-Language": "en-US,en;q=0.9", "Referer": "https://yugipedia.com/"})
        self.sessions = [("requests+bot-UA", s1), ("requests+browser-UA", s2)]
        try:   # opsional: meniru TLS/Chrome asli -> paling ampuh melawan Cloudflare
            from curl_cffi import requests as cr
            self.sessions.append(("curl_cffi-chrome", cr.Session(impersonate="chrome")))
        except ImportError:
            pass

    def get(self, url, params=None):
        order = self.sessions
        if self.mode is not None:
            order = [x for x in self.sessions if x[0] == self.mode]
        last = None
        for name, sess in order:
            try:
                r = sess.get(url, params=params, timeout=60)
            except Exception as e:           # noqa
                last = f"{name}: {e}"
                continue
            if r.status_code == 200:
                if self.mode is None:
                    self.mode = name
                    print(f"  (koneksi OK via {name})")
                time.sleep(DELAY)
                return r
            last = f"{name}: HTTP {r.status_code}"
            if r.status_code == 429:
                time.sleep(10)
        raise RuntimeError(last or "gagal")


fetcher = Fetcher()


def api(params):
    params = dict(params, format="json", formatversion=2)
    err = None
    for attempt in range(3):
        try:
            return fetcher.get(API, params).json()
        except (RuntimeError, ValueError) as e:
            err = e
            print(f"  ! API error ({e}), ulangi...", file=sys.stderr)
            time.sleep(3 * (attempt + 1))
    raise ApiBlocked(str(err))


class ApiBlocked(Exception):
    pass


# --------------------------------------------------------------------------
# 1. Daftar kartu (Konami ID + judul halaman)
# --------------------------------------------------------------------------
def fetch_list(page):
    try:
        data = api({"action": "parse", "page": page, "prop": "text", "redirects": 1})
        html = data.get("parse", {}).get("text", "")
    except ApiBlocked:
        print("  API diblokir, mencoba halaman HTML biasa...", file=sys.stderr)
        url = "https://yugipedia.com/wiki/" + page.replace(" ", "_")
        html = fetcher.get(url).text
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for tr in soup.select("table tr"):
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue
        m = re.search(r"\d[\d,]*", tds[0].get_text())
        a = tds[1].find("a", href=True)
        if not m or not a:
            continue
        title = a.get("title") or a.get_text()
        if "redlink=1" in a["href"]:
            continue
        out.append({"id": int(m.group().replace(",", "")), "title": title.strip()})
    return out


# --------------------------------------------------------------------------
# 2. Parser wikitext sederhana (tanpa dependensi tambahan)
# --------------------------------------------------------------------------
def find_template(text, name_part):
    """Kembalikan isi {{...}} pertama yang namanya mengandung name_part."""
    m = re.search(r"\{\{\s*" + name_part, text, re.I)
    if not m:
        return None
    i, depth, start = m.start(), 0, m.start()
    while i < len(text):
        if text.startswith("{{", i):
            depth += 1
            i += 2
        elif text.startswith("}}", i):
            depth -= 1
            i += 2
            if depth == 0:
                return text[start + 2:i - 2]
        else:
            i += 1
    return None


def split_params(body):
    """Pisah 'a=b | c=d' pada '|' tingkat-atas (abaikan yang di dalam {{}} / [[]])."""
    parts, buf, depth_t, depth_l, i = [], [], 0, 0, 0
    while i < len(body):
        two = body[i:i + 2]
        if two == "{{":
            depth_t += 1; buf.append(two); i += 2; continue
        if two == "}}":
            depth_t -= 1; buf.append(two); i += 2; continue
        if two == "[[":
            depth_l += 1; buf.append(two); i += 2; continue
        if two == "]]":
            depth_l -= 1; buf.append(two); i += 2; continue
        if body[i] == "|" and depth_t == 0 and depth_l == 0:
            parts.append("".join(buf)); buf = []
        else:
            buf.append(body[i])
        i += 1
    parts.append("".join(buf))
    return parts


def parse_fields(template_body):
    fields = {}
    for p in split_params(template_body)[1:]:
        if "=" not in p:
            continue
        k, v = p.split("=", 1)
        fields[k.strip().lower()] = v.strip()
    return fields


def wiki_to_text(s):
    if not s:
        return ""
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)                         # tag HTML
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)  # [[a|b]] -> b
    for _ in range(3):                                     # {{tpl|x}} -> x
        s = re.sub(r"\{\{[^{}|]*\|([^{}]*)\}\}", lambda m: m.group(1).split("|")[-1], s)
    s = s.replace("'''", "").replace("''", "")
    lines = [re.sub(r"[ \t]+", " ", l).strip() for l in s.split("\n")]
    return BR_JOIN.join(l for l in lines if l)


def parse_stat(v):
    v = wiki_to_text(v)
    if re.fullmatch(r"\d+", v):
        return int(v)
    return v or None


def ensure_period(s):
    return s if (not s or s[-1] in ".!?\"”)」』") else s + "."


def build_effect(f):
    """Susun teks efek seperti pada file contoh."""
    materials = wiki_to_text(f.get("fusion_material") or f.get("materials") or "")
    materials = materials.replace("-Type", " Type")   # gaya penulisan file contoh
    req = wiki_to_text(f.get("requirement") or "")
    eff = wiki_to_text(f.get("text") or f.get("effect") or "")
    cont = wiki_to_text(f.get("continuous_effect") or f.get("continuous") or "")
    multi = wiki_to_text(f.get("multi_choice_effect") or f.get("multi-choice_effect") or "")

    if "[REQUIREMENT]" in eff or "[EFFECT]" in eff or "[CONTINUOUS EFFECT]" in eff:
        return (materials + eff).strip()          # teks sudah berlabel

    out = materials
    if req or eff or cont or multi:
        if req or cont or multi or materials:
            if req:
                out += "[REQUIREMENT] " + req
            elif eff or cont or multi:
                out += "[REQUIREMENT] None"
    if multi:
        out += "[MULTI-CHOICE EFFECT] " + multi
    if cont:
        out += "[CONTINUOUS EFFECT] " + cont
    if eff:
        out += ("[EFFECT] " + eff) if (req or cont or multi or materials) else eff
    return out.strip()


def card_rows(title, wikitext, set_filter=None):
    body = find_template(wikitext, r"CardTable2")
    if body is None:
        return []
    f = parse_fields(body)

    name = re.sub(r"\s*\(Rush Duel\)\s*$", "", title)
    atk, deff = parse_stat(f.get("atk")), parse_stat(f.get("def"))
    ctype = wiki_to_text(f.get("card_type") or "").lower()
    is_monster = ctype == "monster" or atk is not None or deff is not None \
        or bool(re.search(r"/\s*(Effect|Normal|Fusion|Ritual)", f.get("types", "")))
    if ctype in ("spell", "trap"):
        is_monster = False

    type_val, subs = None, []
    if is_monster:
        parts = [p.strip() for p in re.split(r"\s*/\s*", wiki_to_text(f.get("types", ""))) if p.strip()]
        if parts:
            type_val, subs = parts[0], parts[1:MAX_SUBTYPES + 1]

    effect = build_effect(f)

    numbers = []
    for n in CARDNO_RE.findall(f.get("jp_sets", "") + " " + f.get("sets", "")):
        if n not in numbers:
            numbers.append(n)
    if set_filter:
        numbers = [n for n in numbers if n.startswith(set_filter)]

    rows = []
    for num in numbers:
        row = {c: None for c in COLUMNS}
        row.update({"Card Number": num, "Card Name": f'"{name}"', "Type": type_val,
                    "ATK": atk if is_monster else None,
                    "DEF": deff if is_monster else None,
                    "EFFECT": effect or None})
        for i, s in enumerate(subs, 1):
            row[f"Sub-Type {i}"] = s
        rows.append(row)
    return rows


# --------------------------------------------------------------------------
# 3. Ambil wikitext per batch
# --------------------------------------------------------------------------
def fetch_wikitext(titles):
    try:
        data = api({"action": "query", "prop": "revisions", "rvprop": "content",
                    "rvslots": "main", "redirects": 1, "titles": "|".join(titles)})
    except ApiBlocked:
        # cadangan: ambil wikitext mentah per halaman (lebih lambat)
        res = {}
        for t in titles:
            url = "https://yugipedia.com/wiki/" + t.replace(" ", "_")
            try:
                res[t] = fetcher.get(url, {"action": "raw"}).text
            except RuntimeError as e:
                print(f"  ! gagal {t}: {e}", file=sys.stderr)
        return res
    res = {}
    for p in data.get("query", {}).get("pages", []):
        revs = p.get("revisions")
        if revs:
            r0 = revs[0]
            content = (r0.get("slots", {}).get("main", {}).get("content")
                       or r0.get("content") or r0.get("*") or "")
            res[p["title"]] = content
    return res


def main():
    global DELAY
    ap = argparse.ArgumentParser(description="Scraper kartu Rush Duel (Yugipedia)")
    ap.add_argument("--list", nargs="+", default=[DEFAULT_LIST],
                    help="nama halaman daftar Yugipedia (boleh lebih dari satu)")
    ap.add_argument("--set", help="hanya printing dengan prefiks ini, mis. RD/CA01")
    ap.add_argument("--id-min", type=int)
    ap.add_argument("--id-max", type=int)
    ap.add_argument("--limit", type=int, help="batasi jumlah kartu (untuk tes)")
    ap.add_argument("-o", "--output", default="DATA_YUGIPEDIA.ods")
    ap.add_argument("--cache", default="yugipedia_cache.json",
                    help="cache wikitext agar bisa dilanjutkan jika terputus")
    ap.add_argument("--delay", type=float, default=DELAY)
    a = ap.parse_args()
    DELAY = a.delay

    entries = []
    for page in a.list:
        try:
            got = fetch_list(page)
        except RuntimeError as e:
            sys.exit(f"Semua cara koneksi diblokir ({e}).\n"
                     "Coba: pip install curl_cffi  lalu jalankan ulang, atau coba dari jaringan lain / matikan VPN.")
        print(f"{page}: {len(got)} kartu")
        entries += got
    seen, uniq = set(), []
    for e in entries:
        if e["title"] not in seen:
            seen.add(e["title"]); uniq.append(e)
    entries = [e for e in uniq
               if (a.id_min is None or e["id"] >= a.id_min)
               and (a.id_max is None or e["id"] <= a.id_max)]
    if a.limit:
        entries = entries[:a.limit]
    if not entries:
        sys.exit("Daftar kartu kosong.")

    cache_path = Path(a.cache)
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}

    titles = [e["title"] for e in entries if e["title"] not in cache]
    for i in range(0, len(titles), BATCH):
        chunk = titles[i:i + BATCH]
        got = fetch_wikitext(chunk)
        # judul bisa dinormalisasi/redirect; cocokkan sebisanya
        for t in chunk:
            key = t if t in got else t.replace("_", " ")
            cache[t] = got.get(key, "")
        if len(got) < len(chunk):
            by_loose = {k: v for k, v in got.items()}
            for t in chunk:
                if not cache[t]:
                    cache[t] = by_loose.get(re.sub(r"\s*\(Rush Duel\)$", "", t) + " (Rush Duel)", "") \
                               or by_loose.get(re.sub(r"\s*\(Rush Duel\)$", "", t), "")
        cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        print(f"  wikitext {min(i + BATCH, len(titles))}/{len(titles)}")

    rows = []
    for e in entries:
        wt = cache.get(e["title"], "")
        r = card_rows(e["title"], wt, a.set) if wt else []
        if not r and wt and not a.set:
            print(f"  ? tanpa printing/infobox: {e['title']}", file=sys.stderr)
        rows += r

    df = pd.DataFrame(rows, columns=COLUMNS).drop_duplicates("Card Number")
    df = df.sort_values("Card Number").reset_index(drop=True)
    out = Path(a.output)
    if out.suffix == ".ods":
        df.to_excel(out, index=False, engine="odf")
    elif out.suffix == ".xlsx":
        df.to_excel(out, index=False)
    else:
        df.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"\nSelesai: {len(df)} baris -> {out}")


if __name__ == "__main__":
    main()